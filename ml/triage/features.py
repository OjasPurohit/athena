"""Causal feature extraction. Session state retains digests, never raw credentials."""
import gzip
import hashlib
import json
import math
import re
from collections import Counter, deque
from importlib.resources import files
from statistics import median

BASE = ("login_attempts_per_min", "unique_usernames", "session_duration", "command_count")
STAGES = {
    "discovery": {"id", "whoami", "ls", "pwd", "uname", "ps", "date"},
    "persistence": {"crontab", "systemctl"},
    "execution": {"sh", "bash", "python", "python3", "perl"},
    "evasion": {"history", "unset", "clear"},
    "probe": {"virt-what", "systemd-detect-virt"},
}


def common_index(key):
    """Optional bundled Django validator data. Only retain keyed membership hashes."""
    try:
        path = files("django.contrib.auth").joinpath("common-passwords.txt.gz")
    except ModuleNotFoundError:
        return None
    with path.open("rb") as source, gzip.open(source, "rt", encoding="utf8") as lines:
        return frozenset(digest(key, line.strip()) for line in lines)


def digest(key, *parts):
    data = json.dumps(parts, separators=(",", ":"), ensure_ascii=True).encode()
    return int.from_bytes(hashlib.blake2b(data, key=key[:64], digest_size=8).digest(), "big")


def normalize(raw):
    raw = re.sub(r"\b(?:https?|ftp)://\S+|\b(?:\d{1,3}\.){3}\d+\b|[a-f0-9:]{5,}:[a-f0-9:]+",
                 " <address> ", raw[:2048].lower())
    return " ".join(re.sub(r"\b(?:0x)?[a-f0-9]{8,}\b|\b[\w-]{18,}\b|\b\d+\b", "<token>", raw).split())


class Counts:
    """Four-row Count-Min with periodic halving and fixed counter count."""
    def __init__(self, width=2048):
        self.rows = [[0] * width for _ in range(4)]
        self.width = width
        self.n = 0

    def get(self, token):
        return min(row[(token >> (i*16)) % self.width] for i, row in enumerate(self.rows))

    def add(self, token):
        for i, row in enumerate(self.rows):
            row[(token >> (i*16)) % self.width] += 1
        self.n += 1
        if self.n >= 8192:
            self.rows = [[v//2 for v in row] for row in self.rows]
            self.n //= 2


class Moments:
    def __init__(self):
        self.n = self.mean = self.m2 = 0
        self.minimum = math.inf
        self.tail = deque(maxlen=64)

    def add(self, x):
        self.n += 1
        delta = x - self.mean
        self.mean += delta / self.n
        self.m2 += delta * (x - self.mean)
        self.minimum = min(x, self.minimum)
        self.tail.append(x)

    def features(self, prefix):
        mean = self.mean
        var = max(0, self.m2 / max(1, self.n))
        std = math.sqrt(var)
        mid = median(self.tail) if self.n else 0
        tail = list(self.tail)
        center = sum(tail) / max(1, len(tail))
        lag = sum((a-center)*(b-center) for a, b in zip(tail, tail[1:]))
        norm = sum((a-center)**2 for a in tail)
        return {prefix+k: v for k, v in dict(
            mean=mean, std=std, min=self.minimum if self.n else 0, cv=std/mean if mean else 0,
            burst=(std-mean)/(std+mean) if std+mean else 0, fano=var/mean if mean else 0,
            lag=lag/norm if norm else 0,
            regularity=sum(abs(g-mid) <= .1*mid for g in tail)/max(1, len(tail))).items()}


class Context:
    def __init__(self, key):
        self.key = key
        self.common = common_index(key)
        self.clients, self.grams, self.contexts = Counts(), Counts(), Counts()


class Prefix:
    def __init__(self, at):
        self.start = self.last = at
        self.n = self.fail = self.success = self.commands = self.entropy = self.common = 0
        self.passwords = self.fail_before = self.typed = self.keystrokes = 0
        self.first_success = self.first_command = self.last_command = None
        self.gaps, self.command_gaps = Moments(), Moments()
        self.users, self.pairs, self.unique_commands = set(), set(), set()
        self.shingles, self.scripts = set(), set()
        self.prev_pair = self.prev_cmd = None
        self.client, self.rare, self.stage = {}, {}, Counter()
        self.hist = [0]*8
        self.surprise = 0
        self.downloaded = False
        self.closed = False

    @staticmethod
    def remember(bucket, token):
        if len(bucket) < 128:
            bucket.add(token)

    def update(self, row, at, ctx):
        kind = row.get("eventid", "")
        key = ctx.key
        if self.n:
            gap = at - self.last
            self.gaps.add(gap)
            self.hist[min(7, int(math.log2(1+10*gap)))] += 1
        self.n += 1
        self.last = at
        age = at-self.start
        self.closed |= kind == "cowrie.session.closed" or row.get("_fixture_end") is True
        for field in ("hassh", "version"):
            if field not in self.client and row.get(field):
                token = digest(key, field, str(row[field])[:256])
                self.client[field] = token
                self.rare[field] = -math.log((ctx.clients.get(token)+1)/(ctx.clients.n+1))
                ctx.clients.add(token)
        if kind in ("cowrie.login.failed", "cowrie.login.success"):
            user = str(row.get("username") or "")[:256]
            if user:
                self.remember(self.users, digest(key, user))
            if row.get("password") is not None:
                password = str(row["password"])[:512]
                pair = digest(key, user, password)
                self.remember(self.pairs, pair)
                if self.prev_pair is not None:
                    self.remember(self.shingles, digest(key, self.prev_pair, pair))
                self.prev_pair = pair
                self.passwords += 1
                self.entropy += sum(-v/len(password)*math.log2(v/len(password))
                                    for v in Counter(password).values())
                if ctx.common is not None:
                    self.common += digest(key, password.lower().strip()) in ctx.common
            if kind.endswith("failed"):
                self.fail += 1
                self.fail_before += self.first_success is None
            else:
                self.success += 1
                if self.first_success is None:
                    self.first_success = age
        if kind in ("cowrie.command.input", "cowrie.command.failed"):
            raw = row.get("input")
            if not isinstance(raw, str) or not raw:
                raw = str(row.get("message") or "").removeprefix("CMD: ")
            cmd = normalize(raw)
            if cmd:
                if self.last_command is not None:
                    self.command_gaps.add(at-self.last_command)
                else:
                    self.first_command = age
                self.last_command = at
                self.commands += 1
                token = digest(key, cmd)
                self.remember(self.unique_commands, token)
                gram = digest(key, self.prev_cmd, token)
                self.remember(self.scripts, gram)
                history = digest(key, self.prev_cmd)
                probability = (ctx.grams.get(gram)+1)/(ctx.contexts.get(history)+1024)
                self.surprise -= math.log(min(1, probability))
                ctx.contexts.add(history)
                ctx.grams.add(gram)
                self.prev_cmd = token
                for segment in re.split(r"[;&|]", cmd):
                    word = (segment.split() or [""])[0].split("/")[-1]
                    for stage, words in STAGES.items():
                        if word in words:
                            self.stage[stage] += 1
                    if word in STAGES["execution"] and self.downloaded:
                        self.stage["download_execute"] = 1
                    self.downloaded |= word in ("wget", "curl")
        if kind == "cowrie.session.file_download":
            self.downloaded = True
            self.stage["downloads"] += 1
        if kind == "cowrie.session.file_upload":
            self.stage["uploads"] += 1
        if kind in ("cowrie.direct-tcpip.request", "cowrie.direct-tcpip.data"):
            self.stage["forward"] += 1
        gaps = row.get("tty_gaps_ms")
        if isinstance(gaps, list):
            for gap in gaps[:256]:
                if isinstance(gap, (float, int)) and 0 <= gap < 60000:
                    self.keystrokes += 1
                    self.typed += gap >= 30

    def vector(self, ctx):
        attempts = self.fail+self.success
        duration = max(1., self.last-self.start)
        features = dict(login_attempts_per_min=60*attempts/duration,
                        unique_usernames=max(int(bool(attempts)), len(self.users)),
                        session_duration=duration, command_count=self.commands,
                        failed_login_count=self.fail, attempts=attempts, unique_pairs=len(self.pairs),
                        password_entropy=self.entropy/max(1,self.passwords),
                        common_fraction=self.common/self.passwords if self.passwords and ctx.common is not None else -1,
                        first_success=self.first_success if self.first_success is not None else -1,
                        failures_before_success=self.fail_before,
                        first_command=self.first_command if self.first_command is not None else -1,
                        typed_fraction=self.typed/self.keystrokes if self.keystrokes else -1,
                        distinct_commands=len(self.unique_commands),
                        surprisal=self.surprise/max(1,self.commands),
                        hassh_rarity=self.rare.get("hassh",-1), version_rarity=self.rare.get("version",-1))
        features.update(self.gaps.features("gap_"))
        features.update(self.command_gaps.features("cmd_gap_"))
        features.update({k:self.stage[k] for k in (*STAGES, "download_execute", "downloads", "uploads", "forward")})
        return features
