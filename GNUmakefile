PYTHON = python

eval: FORCE
	$(PYTHON) -u -m eval.harness

reproduce: FORCE
	$(PYTHON) research/baseline/reproduce.py

check: FORCE
	$(PYTHON) -m pytest tests -q

FORCE:
