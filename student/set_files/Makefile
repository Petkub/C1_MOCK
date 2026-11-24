# Linux / macOS, inside this set folder (e.g. Mock_03):
#   make      judge the whole set (problem folders 1 ... 8)
#   make 5    judge problem 5 only
PYTHON ?= python3
JUDGE  := $(PYTHON) ../Judge/judge.py

all:
	@$(JUDGE)

1 2 3 4 5 6 7 8:
	@$(JUDGE) $@

.PHONY: all 1 2 3 4 5 6 7 8
