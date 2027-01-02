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
Only a film that is free to use: a public-domain mark at the Internet Archive, 96 years old or more, and a director who died at least 71 years ago. The film's sound is never used. The words are our own commentary, written from Wikipedia and a second source. The pictures are the film's own best moments near the place each line talks about.

Find one on **Make > Downloads > Find a film to explain**: each result says if it is free to use and has its own buttons.

## A new film explained
Most movie explanation channels talk over clips of the film and cut them short so the automatic matching misses them. That hides the copying, it does not make it allowed. Read on 2 January 2027:

- A US court (KADOKAWA, 17 July 2026) said recap videos that describe and narrate the story are not fair use, and ordered YouTube to name three channels of 350,000 to 500,000 subscribers. They have appealed. [TorrentFreak](https://torrentfreak.com/court-rejects-fair-use-claim-orders-youtube-to-unmask-anime-recap-channels/)
- In Japan, makers of ten-minute "fast movies" were ordered to pay about $3.5 million. [TorrentFreak](https://torrentfreak.com/youtubers-must-pay-3-5m-for-uploading-10-minute-movie-edits-221118/)
- On YouTube the film's owner can block a video or take its income, and three copyright strikes can close the channel. Giving credit, a disclaimer or owning the disc does not change that. [YouTube](https://support.google.com/youtube/answer/9783148)
- YouTube pays for clips only with real criticism or commentary added, and not for mass-made recaps. [YouTube](https://support.google.com/youtube/answer/1311392)

So for a new film: explain and judge it in your own words, over pictures you made or may use (3D scenes, maps, timelines, free photos). No clips, no film sound, no poster. In the studio, put a topic such as "The ending of FILM NAME, explained" in the topic queue and press **Documentary** or **Short**: it uses only pictures whose licence passes. This lowers the risk; it is not legal advice.

## Who it is for
`config/audience.json` names the viewers (US, UK, Europe), the countries that are searched and the posting times.
