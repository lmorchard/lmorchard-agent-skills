# demo-video project commands. SKILL is the skill's scripts folder.
SKILL ?= $(HOME)/.agents/skills/demo-video/scripts
TAKE ?=

.PHONY: help check sync sync-write prompter audition mic-check animatic scratch split preview final test-split

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

check: ## Do the cues in takes.json match the paragraphs of beats.md?
	python3 $(SKILL)/cues.py check

sync: ## After a script edit: show the cue changes (dry run)
	python3 $(SKILL)/cues.py sync

sync-write: ## After a script edit: apply the cue changes
	python3 $(SKILL)/cues.py sync --write

prompter: ## Build the teleprompter page and open it
	python3 $(SKILL)/prompter.py
	open out/prompter.html

mic-check: ## Before the take: make mic-check TAKE="captures/<10 s test>.mkv"
	@test -n "$(TAKE)" || { echo 'usage: make mic-check TAKE="captures/<file>.mkv"'; exit 2; }
	python3 $(SKILL)/mic_check.py "$(TAKE)" --play

animatic: ## Picture-only preview, timed from word counts
	python3 $(SKILL)/stitch.py --no-narration
scratch: ## Stand-in TTS narration + preview (macOS say)
	python3 $(SKILL)/scratch.py
	python3 $(SKILL)/stitch.py --scratch


split: ## Split a narration take: make split TAKE="captures/<file>.mkv"
	@test -n "$(TAKE)" || { echo 'usage: make split TAKE="captures/<file>.mkv"'; exit 2; }
	python3 $(SKILL)/narration.py "$(TAKE)"

audition: ## Audition split cuts from narration/map.json in a browser
	python3 $(SKILL)/audition.py

preview: ## Full preview with the narration
	python3 $(SKILL)/stitch.py

test-split: ## Regression test for the narration split (the skill's take + tests/split-*.json)
	python3 $(SKILL)/../tests/test_narration.py $(wildcard tests/split-*.json)

final: ## Release a preview with its captions, and tag it: make final PREVIEW=16
	@test -n "$(PREVIEW)" || { echo 'usage: make final PREVIEW=<number>'; exit 2; }
	python3 $(SKILL)/release.py $(PREVIEW)
