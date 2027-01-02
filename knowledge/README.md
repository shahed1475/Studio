# What the writers know

One file for each kind of video. Every script for that kind is written with its `## Craft` lines in the prompt (`knowledge.py`). You can edit the files; the studio never changes them.

Beside them the studio keeps its own notes in `data/agent/knowledge.json`: the mistakes its checks keep finding in new scripts, and what it learned by reading the articles under `## Read again`, at most one kind of video a week. A note is kept only when its quote really stands in the article. See and remove them with `python run.py knowledge`.
