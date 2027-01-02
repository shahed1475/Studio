# Films, UGC videos and film explainers
All three are on **Make > New video**. Each one comes back as a draft on hold: you watch it, then release it.

| You want | Type | By hand |
|---|---|---|
| A 3D film of about a minute | one sentence | `python run.py stage cartoon "IDEA"` |
| A UGC video | the product and what it does | `python run.py stage ugc "IDEA"` |
| A film of about two minutes | one sentence | `python run.py stage film "IDEA"` |
| Your own screenplay | a file like `examples/the-last-light.screenplay.json` | `python run.py stage FILE.json` |
| A classic film explained | its archive.org address | `python run.py film explain IDENTIFIER [--long]` |

## 3D films and UGC (stage.py)
One model request writes the screenplay; fixed rules check it. Everything after that runs on the PC and costs nothing: voices, mouths that follow the voice, Blender pictures, music, rain and sea. The characters are stylised, not real people. Nothing in the film belongs to anyone else.

Pictures are drawn at half size, 12 a second, then enlarged: about 30 minutes of drawing for each half minute of film without a graphics card. A film that was stopped goes on where it was. `python stage.py film FILE.json --draft` draws one picture of each shot first.

It needs Blender in `~/tools/blender` (it is there on the home PC) or `pip install bpy`. Places it can draw: a room, a street, hills, a lighthouse and its lamp room, a boat at sea. Words and looks are in `config/stage.json`.

A UGC video says "AI-made character and voice" on screen and never claims to be a customer. That wording is a fake review in US and UK law.

## A classic film explained (filmexplain.py)
Only a film that is free to use: a public-domain mark at the Internet Archive, 96 years old or more, and a director who died at least 71 years ago. The film's sound is never used. The words are our own commentary, checked against Wikipedia and a second source. The pictures are the film's own best moments near the place each line talks about.

## Who it is for
`config/audience.json` names the viewers (US, UK, Europe), the countries that are searched and the posting times.
