# Films, UGC videos and film explainers
All three are on **Make > New video**. Each one comes back as a draft on hold: you watch it, then release it.

| You want | Type | By hand |
|---|---|---|
| A 3D film of about a minute | one sentence | `python run.py stage cartoon "IDEA"` |
| A UGC video | the product and what it does | `python run.py stage ugc "IDEA"` |
| A film of about two minutes | one sentence | `python run.py stage film "IDEA"` |
| Your own screenplay | a file like `examples/the-last-light.screenplay.json` | `python run.py stage FILE.json` |
| A classic film explained | its archive.org address | `python run.py film explain IDENTIFIER [--long]` |
| A film explained with your own clips | **Make > Downloads** | `python run.py film mix "FILM NAME" YEAR SET [--long]` |

## 3D films and UGC (stage.py)
One model request writes the screenplay; fixed rules check it. Everything after that runs on the PC and costs nothing: voices, mouths that follow the voice, Blender pictures, music, rain and sea. The characters are stylised, not real people. Nothing in the film belongs to anyone else.

Pictures are drawn at half size, 12 a second, then enlarged: about 30 minutes of drawing for each half minute of film without a graphics card. A film that was stopped goes on where it was. `python stage.py film FILE.json --draft` draws one picture of each shot first.

It needs Blender in `~/tools/blender` (it is there on the home PC) or `pip install bpy`. Places it can draw: a room, a street, hills, a lighthouse and its lamp room, a boat at sea. Words and looks are in `config/stage.json`.

A UGC video says "AI-made character and voice" on screen and never claims to be a customer. That wording is a fake review in US and UK law.

Every character gets a fitting voice from its cast sheet (child, teenager, old man, villain, monster, wizard, robot, British, and more), and two people of the same kind never share one while there is a like voice left. The voices and the words that pick them are in `config/stage.json`.

The music follows the story, or you choose one song for the whole film: the Music box on Make > New video, or `--music=adventure`. All of it is made by code, so nobody can claim it. To add a song, add an entry with a `label` under `music` in `config/stage.json`.

## What the script writers know (knowledge.py)

Each kind of video has a page in `knowledge/`: movie, cartoon, UGC, documentary, movie explanation and Short. Its craft lines go into every script of that kind. The studio adds two things by itself: the mistakes its checks keep finding, and notes from the articles the page names, one kind a week at most, each kept only when its quote really stands in the article. See it on Schedule > Autopilot > Research under "What the writers know", or with `python run.py knowledge`.

## A classic film explained (filmexplain.py)
Only a film that is free to use: a public-domain mark at the Internet Archive, 96 years old or more, and a director who died at least 71 years ago. The film's sound is never used. The words are our own commentary, written from Wikipedia and a second source. The pictures are the film's own best moments near the place each line talks about.

Find one on **Make > Downloads > Find a film to explain**: each result says if it is free to use and has its own buttons.

## A new film explained
Most movie explanation channels talk over clips of the film and cut them short so the automatic matching misses them. That hides the copying, it does not make it allowed. Read on 2 January 2027:

- A US court (KADOKAWA, 17 July 2026) said recap videos that describe and narrate the story are not fair use, and ordered YouTube to name three channels of 350,000 to 500,000 subscribers. They have appealed. [TorrentFreak](https://torrentfreak.com/court-rejects-fair-use-claim-orders-youtube-to-unmask-anime-recap-channels/)
- In Japan, makers of ten-minute "fast movies" were ordered to pay about $3.5 million. [TorrentFreak](https://torrentfreak.com/youtubers-must-pay-3-5m-for-uploading-10-minute-movie-edits-221118/)
- On YouTube the film's owner can block a video or take its income, and three copyright strikes can close the channel. Giving credit, a disclaimer or owning the disc does not change that. [YouTube](https://support.google.com/youtube/answer/9783148)
- YouTube pays for clips only with real criticism or commentary added, and not for mass-made recaps. [YouTube](https://support.google.com/youtube/answer/1311392)

So for a new film: explain and judge it in your own words, over pictures you made or may use (3D scenes, AI clips, maps, timelines, free photos). No clips of the film without permission, no film sound, no poster.

### With your own clips (myclips.py, clipexplain.py)
1. **Make > Downloads > Add your own clips**: choose files, say what each one shows, name the set and choose the reason: you made it, you made it with an AI tool, its owner gave permission (write down who), or it is free to use (paste the page that says so). There is no choice for a clip copied from a film or another channel.
2. **Explain a film with your clips**: the film's name and year, tick one or more sets (downloaded free clips count too, at least 3 files), then **Short** or **4 minute video**.

The writer gets your words about each clip and picks one for every line. The best pictures are shown, a clip used again goes on where it stopped, and no clip's sound is used. Permission and free-licence credits go in the description, and a video with an AI clip gets the AI label. Your reason is your word: the studio cannot check it.

### Without clips
Put a topic such as "The ending of FILM NAME, explained" in the topic queue and press **Documentary** or **Short**: it uses only pictures whose licence passes. This lowers the risk; it is not legal advice.

## What the big explanation channels do (studied 2 January 2027)
Cine Recaps BD (51 uploads) and recap videos with the most views since October. Used in the script rules (`filmexplain.story_rules`):

- The first 35 seconds give a problem and what is at stake, then ask what happens. Only then the film is named.
- They talk to "you", say a person's role with the name, remind you later who it was, and open each part with a question.
- Titles sell the situation (a bank robbed without a weapon), not the film. Heists, prison breaks, spies and survival do best: 0.15 to 1.64 million views a video.
- Long: 21 to 44 minutes, one about every 4 or 5 days, mostly older films even when the title says "latest".
- What we do differently: a third of our lines judge and explain, which they leave out. That is what YouTube and the courts look for, and we do not show a film we may not use.
- They do not say where their copies come from. Several descriptions say the footage belongs to others and claim fair use.

## Who it is for
`config/audience.json` names the viewers (US, UK, Europe), the countries that are searched and the posting times.
