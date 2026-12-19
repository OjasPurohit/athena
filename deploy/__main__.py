"""Run the private local tools from the repository root."""
import argparse
from pathlib import Path

from .archive import PRIVATE, archive, atomic_gzip, derived, fingerprint, release_rows, secret
from .local import application, configure, page, playback


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_subparsers(dest="mode",required=True)
    for mode in ("dev","demo","live","preview","stack","kill","down","lock"):
        actions.add_parser(mode)
    for mode in ("replay","archive","rebuild","review","restore"):
        actions.add_parser(mode).add_argument("file",type=Path)
    args=parser.parse_args()
    if args.mode in ("stack","kill","down","lock"):
        from .stack import control
        control(args.mode)
        return
    if args.mode=="archive":
        print(archive(args.file))
        return
    if args.mode in ("rebuild","review","preview","restore"):
        configure("replay")
        from api.state import Store
        store=Store()
        if args.mode=="preview":
            dest=Path("dist/Athena-Local-Demo.html")
            dest.parent.mkdir(exist_ok=True)
            dest.write_text(page(playback(store)),encoding="utf8")
            print(dest.resolve())
            return
        source=args.file
        if args.mode=="restore":
            import httpx
            from .archive import restore
            from .local import ES
            if not (PRIVATE/"password").exists():
                raise ValueError("Local stack has not been provisioned")
            with httpx.Client(base_url=ES,auth=("elastic",secret("password")),trust_env=False,timeout=20) as client:
                print(restore(store,source,client))
            return
        target=PRIVATE/args.mode/(fingerprint(source)+".jsonl.gz")
        rows=(derived(store,source) if args.mode=="rebuild" else
              release_rows(source,bytes.fromhex(secret("review-"+fingerprint(source)))))
        print(atomic_gzip(target,rows),"records in",target)
        return
    import uvicorn
    server=application(args.mode, getattr(args,"file",None))
    print("Local monitor http://127.0.0.1:8001/  |  Stop with Ctrl+C")
    print("Read token stored at",PRIVATE/"read-token")
    uvicorn.run(server, host="127.0.0.1",port=8001,workers=1,proxy_headers=False,
                ws="websockets-sansio",ws_max_size=1024,ws_per_message_deflate=False,
                access_log=False)


if __name__=="__main__":
    main()
