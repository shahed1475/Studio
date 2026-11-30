# test      : the fast tests (about 2.5 min). The candy-plugin end-of-turn
#             check runs this target and kills anything over ~200 s.
# test-all  : the whole suite (about 21 min). Still the rule before every commit.
#
# Left out of `test` (timed on 30 Nov 2026, junit report): the real-Chrome
# browser tests and the render recovery test, about 1,080 s of the 1,234 s.

PYTEST = .venv/bin/pytest -q -p no:cacheprovider

SLOW = tests/test_ui_behaviour.py \
       tests/test_mydownloads_ui.py \
       tests/test_reports_page.py \
       tests/test_research_panels.py \
       tests/test_mydownloads_dashboard.py \
       tests/test_final_parts.py \
       tests/test_review_panel_ui.py \
       tests/test_render_recovery.py \
       tests/test_anthropic_ui.py

.PHONY: test test-all

test:
	$(PYTEST) $(addprefix --ignore=,$(SLOW))

test-all:
	$(PYTEST)
