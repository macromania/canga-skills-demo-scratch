# The demo's own make targets. The app's Makefile includes this file.

.PHONY: help start

help:
	@echo "make start   Prepare your fork of canga-skills-demo and switch it to the lean start:"
	@echo "             checks what you need, points gh at your fork, creates the labels the skills"
	@echo "             use, limits issues and comments to collaborators, replaces your fork's main"
	@echo "             with stage/0-lean-start (after asking), and restores the skills."
	@echo "             Options: make start ARGS=--dry-run  (check only)   ARGS=--yes  (don't ask)"

start:
	@python3 tools/demo/start.py $(ARGS)
