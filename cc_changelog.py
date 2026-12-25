"""ClipCutter's version number and change log, shown when Tevis clicks the version in the sidebar.

Every update that reaches the app needs a new entry at the top. deploy.sh and the pre-push check
(scripts/check_version.py) stop an update that has none.

Numbers: the first goes up for a big new area, the second for new features, the third for fixes only.
Write each line for Tevis: what he will notice, in plain words, no file or code names.
"""

KINDS = ("new", "better", "fixed")

RELEASES = [
    {"version": "6.25.0", "date": "2026-12-25", "title": "Shorts and exports finish sooner", "changes": [
        ("better", "Your Mac used to slow ClipCutter to about a quarter of its speed once you worked in another app for half a minute, and Shorts took far longer for it. ClipCutter now asks for full speed while a job is running, and stops asking when it's done. During a live show it doesn't ask, so your stream keeps the room."),
        ("better", "Shorts cut you out and make the graphics at the same time instead of one after the other. The Short itself looks the same."),
        ("better", "A new video starts on the color look you used last, and that's the one ClipCutter gets ready while you review. Before, it always got Look 1 ready, so choosing Look 2 meant waiting at the export."),
        ("new", "ClipCutter now keeps how long every job took, so we can see what's slow and whether a change really helped."),
    ]},
    {"version": "6.24.1", "date": "2026-12-24", "title": "News that's ready when you open your Mac", "changes": [
        ("fixed", "The news check could start while your Mac was closed, crawl for hours and miss topics. It now waits until your Mac is really open. If your Mac sleeps in the middle of a check, that check ends, keeps what it found, and the rest starts again as soon as you're back."),
        ("better", "Your Mac no longer dozes off by itself while a news check is running. Closing the lid still puts it to sleep."),
        ("fixed", "One oddly written answer could spoil a whole news check. That topic is now looked at again and the others carry on."),
        ("fixed", "News could stay on searching until you restarted ClipCutter."),
        ("fixed", "Title ideas now ask once more by themselves when the AI comes back empty."),
        ("fixed", "The picture of you inside the title and the subscribe page now also matches your voice on videos color graded before the last update, and on exports without a color look."),
        ("better", "An idea you cleared stays away when another outlet tells the same story in very different words."),
        ("better", "If you ever add a paid Claude key, it uses the current Claude model. The old one has been switched off."),
    ]},
    {"version": "6.24.0", "date": "2026-12-24", "title": "Clear an idea you've already covered", "changes": [
        ("new", "Every idea has an X now. Click it and the idea is gone, and the next best one moves up. It stays away for a week, also when the news brings the same story again. Market Desk keeps the story."),
        ("new", "Cleared one by mistake? Click Undo, or open the cleared list under your ideas and put it back."),
        ("fixed", "The picture of you inside the title and the subscribe page could run one frame beside your voice. Your recordings start their picture one frame after the sound, and the color step now fills that gap."),
        ("fixed", "When the AI came back empty while writing your YouTube description or X post, you got a long error in computer language. ClipCutter now asks once more by itself, and if that fails too, it tells you in plain words."),
        ("fixed", "Exporting twice could ask for the same description twice, and one failed try left a red error on a page where everything was ready. It's now asked for once, and a finished description clears the old error."),
    ]},
    {"version": "6.23.1", "date": "2026-12-24", "title": "The title plays over the end of your hook", "changes": [
        ("better", "The film reel title now starts while you're still talking. It covers the last six seconds or so of your hook, about 80% of the title, with your voice going on under it. Then it finishes on its own and the video goes on. Before, it only started on your last words."),
        ("better", "The picture of you inside the title is the same moment you hear, also when there's a cut in that stretch."),
        ("better", "Other graphics keep clear of the title. If one had to be left out for it, the export tells you which."),
        ("fixed", "The subscribe page could go missing when the same video was exported twice at once. A second click on Export now follows the one that's already running."),
    ]},
    {"version": "6.23.0", "date": "2026-12-24", "title": "Ideas from the news and your own numbers", "changes": [
        ("new", "Ideas is a new tab next to Market Desk. It takes the day's news and puts up to five stories on top: big news, on stocks that do well on your channel, that you haven't just covered. Open one for the story, an angle to start from, and your best and latest videos on that stock."),
        ("new", "One video can cover several stories. In Make a video, click Add another story and pick from the day's news. Every story, its numbers and its links go in the description, and the other tickers go on the card."),
        ("new", "A story can also go into a video you already have. In Make a video, choose Add to a video you have. Your notes on that card stay, and the story goes below them."),
        ("new", "Ideas also shows stocks that do well for you but haven't had a video in a week or more, the typical views for each stock next to your usual video, and your latest videos."),
        ("better", "This replaces the old video ideas and channel stats below the news. The targets are still on your calendar."),
        ("fixed", "Updating your channel numbers with a file ClipCutter can't use no longer replaces the good one. The file before is always kept next to the new one."),
    ]},
    {"version": "6.22.0", "date": "2026-12-24", "title": "Your live show next to the news", "changes": [
        ("new", "While you're live, the side bar in Market Desk starts with your show: a big timer, the stream's name, buttons for a timestamp and a clip, and your marks with their notes, newest on top. It stays in place while you scroll the news. Coming up today and the watchlist sit below it. Your other screens keep the bar at the bottom."),
        ("new", "Click a mark in that list to change its note. The X removes it."),
        ("better", "The button that folds the menu on the left is now a round arrow on the menu's edge, always in view. Double-clicking an empty spot in the menu does the same."),
        ("better", "The T and C keys are gone. Only a click makes a mark, so typing in another window or on another screen can't leave one by accident."),
    ]},
    {"version": "6.21.0", "date": "2026-12-24", "title": "Take timestamps from any screen, and a better Market Desk", "changes": [
        ("new", "While you're live, a bar at the bottom of every screen shows the stream time. Press T for a timestamp or C for a clip, or click the buttons. The time is saved the moment you press, and you can type a note after. It all lands in the same lists as on your livestream page."),
        ("new", "While you're live, every story in Market Desk has a Mark button. It saves a timestamp with the headline as its note."),
        ("fixed", "A half typed note on the livestream page no longer disappears when you look at another screen and come back."),
        ("new", "Open Full breakdown on a story when you need more to say on stream: the background, why it matters in depth, the good case, the bad case and what to watch. The next news run writes one for the main stories. For any other story, click Write a full breakdown and it takes about a minute."),
        ("better", "Top stories always have their own block, with More news below. Both show the newest first. You can switch to Most important, by sector, and it remembers your choice."),
        ("better", "Bigger titles, larger text and more room between the parts of a story."),
        ("new", "Filter the news by ticker, by time (last hour, last 3 or 12 hours, today only), or both."),
        ("new", "The menu on the left folds down to icons, so the news gets the whole window. Click the bottom icon to bring it back. It stays the way you left it."),
        ("new", "Futures, the 10-year yield and crypto run across the top as one ticker tape. It pauses while your mouse is on it."),
        ("better", "Coming up today replaces the mortgage rates table: today's economic data, earnings and other events by time, with the results once they're in."),
        ("better", "Click anywhere in a story to open or close it, not only on its headline."),
        ("better", "Tickers in the news, your watchlist and Coming up are pills with the company's logo. Anthropic's logo now shows for ANT, on your calendar too."),
    ]},
    {"version": "6.20.0", "date": "2026-12-24", "title": "Market Desk is your news list", "changes": [
        ("new", "Market Desk now has the day's market news: the top stories for your show, then everything else in one line each, grouped by sector. Open a story for what happened, the numbers, why it matters, what isn't settled, a question to ask on air, and links to the articles."),
        ("new", "It checks by itself on market days at 6:40 AM and 1:40 PM Eastern, before both shows. If your Mac was asleep, it starts as soon as ClipCutter is awake. The first stories show up in about two minutes, the whole list in about four. Check now looks any time. It uses only your Claude plan, at no extra cost."),
        ("new", "Later checks only add. New stories are marked New. When something changes in a story you already have, the news goes on top with its time and link, and what you read before stays. For the afternoon show you see only what's new or changed; Whole day shows everything."),
        ("new", "Make a video turns a story into a card. Change the title if you like, pick the day, and the ticker, story, numbers and links are filled in."),
        ("new", "Next to the news: your watchlist with live prices, also before the market opens, what's coming up, and expected and actual numbers for economic reports. The PDF button makes a page to print."),
        ("better", "The video ideas, imported briefs and channel stats are still there, below the news."),
        ("better", "The notes on a video card open tall enough to read."),
    ]},
    {"version": "6.19.0", "date": "2026-12-23", "title": "Approve, and it's ready to post", "changes": [
        ("new", "When you approve a Short, the video is saved to your Downloads, the Short stays on screen under Approved, and its titles, descriptions and captions start writing by themselves. That uses only your Claude plan, at no extra cost. Approving on a livestream's page takes you to the same place."),
        ("new", "Every approved Short also gets a post for X, written as something worth reading without the video. There are two to pick from: Your take, and an Open question to get people talking. Type in it, or say what should change and have it written again. If it has a number you don't say in the video, it points that out."),
        ("better", "One tick, Posted everywhere, covers YouTube, Instagram and TikTok. Open the list next to it when you posted on only some of them. X has its own tick."),
        ("fixed", "Copying an Instagram or TikTok caption now includes its hashtags. They were written but never shown."),
    ]},
    {"version": "6.18.0", "date": "2026-12-23", "title": "Shorts right on the livestream page", "changes": [
        ("new", "After a stream, open it under Livestreams and you'll find Shorts from this stream. Every potential clip you marked becomes a draft by itself, and marks about the same thing are joined into one. Play the draft there, say yes or no, then watch the finished Short and approve it, all on the same page."),
        ("new", "Older streams have a Make Shorts button that does the same. If the recording is on this Mac you can pick it and skip the wait for YouTube."),
        ("better", "Drafting from streams is now on from the start. It uses only your Claude plan, at no extra cost. When the plan can't be used, the drafts wait and it tries again by itself. To turn it off, click Draft Shorts at the top of Livestreams."),
    ]},
    {"version": "6.17.1", "date": "2026-12-23", "title": "Two lists for Shorts", "changes": [
        ("better", "Shorts now has two lists: To decide and Approved. To post and Posted are one list, with the ones you haven't posted yet on top."),
        ("better", "There's no \"I've posted it\" button any more. Tick YouTube, Instagram or TikTok on an approved Short and it's marked as posted. Untick it and it isn't."),
    ]},
    {"version": "6.17.0", "date": "2026-12-23", "title": "Shorts cut more like yours", "changes": [
        ("new", "When you say yes to a Short from a long video, ClipCutter now writes the cut the way you do. It reads the whole video, opens on the news, brings in the results from wherever you said them, and ends on your view. Before, it took one stretch of the video and stopped where that stopped. Expect Shorts of about 1:20 to 2:30, often longer than the idea you said yes to."),
        ("fixed", "Shorts from your rough cuts keep your natural pauses. They were cut hard after every sentence, about 16 cuts a minute where your own rough cut has 4."),
        ("better", "New Shorts change picture as often as the last Short you made yourself."),
    ]},
    {"version": "6.16.1", "date": "2026-12-23", "title": "Fewer cut-off sentence starts", "changes": [
        ("better", "New rough cuts keep more of the first words of your sentences, like \"In Missouri,\" or \"But what I do like here is\". Tested on your 24 finished videos, it finds about 60 of the 87 you had to put back yourself; before it was 43. Now and then a stray word stays in that you'd cut."),
        ("fixed", "After you publish, ClipCutter again sees which graphics you kept. With the new look it thought you had deleted all of them. Your Nebius video is checked again by itself."),
    ]},
    {"version": "6.16.0", "date": "2026-12-23", "title": "Graphics that say something", "changes": [
        ("new", "ClipCutter now spots graphics in a Short that don't say much, like \"Catalyst A\", \"High\" and \"Low\", or only a year. In a new Short it writes them again from what you say at that moment, or now and then leaves you on camera. This takes one more small AI call per Short, only when it finds one."),
        ("new", "For Shorts you already have, press Fix. It lists the graphics that don't say much. Press Rewrite them to see old and new next to each other, then use all of them, pick one by one, or keep the old one. A graphic you keep isn't brought up again."),
        ("new", "Company logos on your graphics, in Shorts and long videos: a small logo in the company's own colors next to its name or ticker, in titles, comparisons, lists, tables and stock charts. Only the 139 logos you confirmed are used, including the Magnificent 7 and most other top stocks. A company without one just shows its name."),
        ("new", "You can add, swap or remove a logo yourself in Graphics, Make your own, Company logos, by ticker or by name. Graphics you already made stay as they are until you render them again."),
        ("new", "Full-screen slides in long videos have a moving background: faint chart paper with dark edges and a soft light passing over it. It keeps moving when you stretch a slide in Resolve. Slides you already made stay as they are until you render them again."),
        ("new", "Your picture, X handle and a Subscribe button now sit in the corner of up to three full-screen slides per video. ClipCutter picks calm ones first, like chapter titles, quotes and news, a few minutes apart and away from your title and subscribe page, and only where the corner is empty."),
        ("better", "When you take a graphic off in Fix, you fill the screen there instead of standing small in front of an empty background."),
        ("fixed", "Let the AI edit it again now really keeps the graphics you changed or took off, as the screen says. It used to replace them. They also stay when you switch a Short between tightened and original."),
    ]},
    {"version": "6.15.1", "date": "2026-12-23", "title": "Captions stay on your voice", "changes": [
        ("fixed", "In a Short with many cuts, captions and graphics slowly ran ahead of your voice, up to half a second near the end. Now they stay in step the whole way. Shorts you already have get this when you make them again."),
    ]},
    {"version": "6.15.0", "date": "2026-12-23", "title": "Tell it what's wrong with a graphic", "changes": [
        ("new", "Every graphic in a Short is now listed under Fix. Stop the video on one, press Fix, type what's wrong in your own words, and you see the old and new graphic next to each other. Nothing changes until you press Use this. You can also retype its words or take it off."),
        ("new", "Fix also shows the next sentences you say after a Short ends. Click one and the Short runs to the end of it, without the takes you cut."),
        ("new", "Shorts have a new background: chart paper with a stock line and its moving average drifting behind you, darker at the top. It's in Shorts where you stand in front of the graphics."),
        ("better", "The subscribe button in Shorts is a little bigger."),
        ("fixed", "When you didn't say a number, a graphic no longer fills in 0, 1 or 100%. It shows your words big instead. Shorts you already have get this when you make them again."),
        ("fixed", "Changing the start or end of a Short no longer doubles words in the captions, like \"a a\" for \"a few\". Doubled captions you already have are put right when you make the Short again."),
    ]},
    {"version": "6.14.0", "date": "2026-12-23", "title": "A film reel title and a subscribe page", "changes": [
        ("new", "Your title is now a film reel. The video you're editing zooms out into a reel of your earlier videos, your channel card lands on it, and a subscribe button drops in and gets clicked. The ten clips around the middle are the same every time."),
        ("new", "ClipCutter makes it when you export and puts it where you say \"let's get into the news\", in the same color look as the rest of the video. The pause there is longer, so the whole title plays before you go on. It adds about 30 seconds to an export."),
        ("new", "You can switch back to your own title picture or video in Settings, under Rough cut."),
        ("new", "When you say \"subscribe and hit the bell\", the video shrinks into its own YouTube page. The mouse clicks Subscribe, the bell and Like on your words, then the page closes back into the video. It follows your cuts, so your lips stay in sync, and graphics planned for that moment wait until it closes."),
        ("new", "The page shows no title, because you pick one later. Change its subscriber count and description, or turn it off, in Settings under Rough cut. You can also hide it in a single video, under Visuals."),
    ]},
    {"version": "6.13.2", "date": "2026-12-23", "title": "Slide titles you can read", "changes": [
        ("fixed", "The title above a slide that zooms in on the numbers is white and in your font again. It was black on navy, so you could hardly read it. ClipCutter marks a graphic made that way so you can render it again."),
        ("fixed", "The money flow and map graphics keep moving when you stretch the clip in Resolve. They used to freeze where the graphic's own time ended."),
        ("fixed", "Rounding only counts when you round out loud, like \"nearly $2 million\", or when the numbers are almost the same. If you say \"a $2 billion investment\" and the graphic says $1.94B, it asks you again."),
    ]},
    {"version": "6.13.1", "date": "2026-12-23", "title": "Keep as written just keeps it", "changes": [
        ("fixed", "Keep as written keeps the graphic with one click, in videos and in Shorts. It never asks for a source or a passage, also not for someone else's quote."),
    ]},
    {"version": "6.13.0", "date": "2026-12-23", "title": "Cleaner cuts, and a bigger you", "changes": [
        ("fixed", "Shorts from livestream clips no longer cut you off as you finish a word. When you talk straight on, the last sound rings out instead of stopping short."),
        ("new", "Stutters are said once. When you repeat a small word, like \"to, to, to\" or \"or or\", only one stays, and the captions and graphics move along. It listens on your Mac, so it uses no AI."),
        ("better", "You are bigger in the cutout look. Your head sits just under the captions, which fills the empty space and lifts your face away from the buttons apps draw at the bottom."),
        ("better", "Captions in Shorts are always one line, and they sit closer to the graphic above them."),
        ("fixed", "Tickers the captions split up, like \"BM &R\" for BMNR, are put back together."),
        ("fixed", "ClipCutter no longer asks about a name it already knows how to fix."),
        ("better", "Number checks in a video now show what the graphic says next to what you said, with one choice for each graphic: Change to how I said it, Keep as written, Edit, or Leave it out."),
        ("better", "Rounding out loud is fine. \"Around 34%\" matches 34.4% and \"nearly $2 million\" matches $1.94M, so those are no longer flagged."),
        ("better", "Graphics in a video are made even when something on them needs a check. Delete what you don't like in Resolve. Only a graphic with no figure to show is left out."),
        ("better", "A quote that got reworded is put back to the exact words when your script has them in quotation marks."),
        ("fixed", "Repeated takes no longer offers a scrap of a sentence, like a 0.1 second take. Every take you can pick is a second or longer and close in length to the others."),
        ("fixed", "Deleting a take no longer starts playing the other one."),
    ]},
    {"version": "6.12.0", "date": "2026-12-23", "title": "You stay on screen in Shorts, and names are spelled right", "changes": [
        ("fixed", "Shorts from a livestream no longer lose you when the stream switches to a shared screen. ClipCutter finds your camera in every layout, even the small box, and never cuts out your guest or the shared screen by mistake."),
        ("fixed", "The opening title is no longer cut off at the bottom. It's redone in the new look, bigger, and it sits above your head when you fill the screen."),
        ("fixed", "Captions stay off your face when you fill the screen. They go under your chin, or above your head when there's no room below."),
        ("fixed", "Graphics in Shorts always end above the captions, so the two never overlap."),
        ("new", "Names are spelled right in Shorts. Misheard companies, tickers and people, like Bite Dance for ByteDance or BIMR for BMNR, are fixed in captions, titles, graphics and descriptions before the video is made. It uses no AI."),
        ("new", "When a name looks wrong but ClipCutter isn't sure, it asks you in Review. Your answer is used everywhere in that Short and remembered for later videos. Names you typed in a script always count as right."),
        ("better", "Drafts from livestream clips keep your usual look with the navy background. The AI no longer switches some of them to another layout."),
        ("better", "The Resolve version of a Short and the layout previews use the same camera and caption positions as the finished video."),
    ]},
    {"version": "6.11.0", "date": "2026-12-22", "title": "Shorts from your livestream clips, and learning from your edits", "changes": [
        ("new", "Open a past livestream's clips and press Draft Shorts. Clips with nearly the same name, like ant, ant 2 and ant 3, are joined where they overlap, your guest is cut out, and you get one clean 2 to 2.5 minute draft in Shorts ideas. Watch it, then say yes to add the background, captions and graphics."),
        ("new", "Turn on Draft Shorts next to Cut clips and the drafts are made by themselves after a stream. It's off until you turn it on. With an AI key it can reorder what you said, usually for under 10 cents a draft. Without one it trims your full answer."),
        ("new", "Three new graphics. The bar to clear shows what was expected, then the real number clears it or falls short. Your slice shows what dilution or a buyback does to each share. Both work in videos and in Shorts."),
        ("new", "The receipt: search your past videos for a call you made and show it with its date and what the stock did since, right or wrong. Find it in Graphics, under Make your own."),
        ("new", "After you publish, ClipCutter compares your finished Resolve project with its own cut and remembers what you changed. It only reads the project. See it in Settings under Learned from you, where you can switch any of it off."),
        ("new", "Place your ad before you export. Pick one of the ads you've used before and one of five suggested breaks, and it's already in the timeline when Resolve opens. It's picked for you on videos marked for a Kalshi ad, and you can choose No ad."),
        ("better", "Rough cuts keep the start of a sentence more often, like the \"Crypto volumes\" in \"Crypto volumes fell 48%\". That was the thing you put back most."),
        ("better", "Graphics you usually delete, such as the portfolio chart, get swapped for another design where possible. You still get as many graphics."),
        ("better", "The smallest words on graphics are bigger, so they can be read on a phone."),
        ("better", "Shorts clean-up has Untick all. On Livestreams, turn off Timestamps first and your clips are cut without waiting for you to tick that the timestamps are posted."),
        ("fixed", "Captions now line up in Resolve when the timeline opens with spare clips in it. You also get a second captions file for after you delete those spares."),
    ]},
    {"version": "6.10.0", "date": "2026-12-22", "title": "Clean up made-up numbers and quotes in Shorts", "changes": [
        ("new", "Review has a Clean up button for Shorts that show a number or quote you never said. You see every fix first and can change any of them, then one button makes the new videos. It uses no AI."),
        ("new", "A made-up quote becomes your own sentence from that moment. A made-up number comes off, and the rest of the graphic stays when it still makes sense. If nothing is left, you're on camera instead."),
        ("new", "You keep the old video until you decide. Watch the new and old versions, then keep one. The other goes to the Trash."),
        ("better", "Numbers in a Short are now checked against your script and what you said just before and after it in the full video, so fewer are held back by mistake."),
        ("better", "New Shorts get the same fixes before their video is made. Anything that can't be fixed is still left out until you confirm it."),
    ]},
    {"version": "6.9.1", "date": "2026-12-22", "title": "Buttons fit on Livestreams", "changes": [
        ("fixed", "The two YouTube buttons in the New show box no longer stick out past its edge. Find it on YouTube is now called Find stream."),
    ]},
    {"version": "6.9.0", "date": "2026-12-22", "title": "One look, easier to read", "changes": [
        ("better", "Small text is bigger on every screen, and the code-style lettering is gone."),
        ("better", "Buttons, switches and labels look the same everywhere. Color now mostly means something: green is done, yellow needs a look, red deletes."),
        ("new", "Settings has six sections with a menu on the left: Video targets, Livestream clips, Rough cut, Graphics, Titles, and Storage and backups. One Save button keeps every section."),
        ("better", "Livestreams, History and Rough cuts now match the rest of the app. Options you rarely change are tucked under a line you can open."),
        ("better", "History shows how many clips you posted each day, or how many shows you did."),
        ("better", "Plainer names in Settings and rough cuts, for example Pauses instead of Dead Space and Repeated takes instead of Multi-Takes."),
        ("better", "Plainer wording in Shorts, Graphics, Title Lab, Thumbnail Lab and X threads too. Nothing was removed."),
        ("fixed", "A video's Share step now shows the X thread you already wrote. It used to say Not written yet. Writing it again asks first, there and on the X threads page, so a draft isn't replaced by accident."),
        ("fixed", "Exported thumbnails without a video folder now save to ClipCutter_Thumbnails in your home folder, because macOS can block the Desktop."),
    ]},
    {"version": "6.8.0", "date": "2026-12-22", "title": "Watch a Short, then approve, fix or skip", "changes": [
        ("new", "Shorts opens on a bigger video with three choices: Approve, Fix or Skip. Your answer brings up the next one, and the A, F and S keys work too."),
        ("new", "Approved Shorts wait in To post, with the titles and captions to copy and a box to tick for each app."),
        ("new", "Fix has the quick changes in one place: start and end, words, captions, layout, or a new AI edit. You can play your new cut before you make the video again."),
        ("better", "Every detailed control is behind one Adjust button. Nothing was removed."),
        ("better", "Anything that needs your attention is listed in plain words before you decide, and videos you can watch now come first."),
        ("fixed", "Shorts made before numbers were checked said unconfirmed graphics were left out. They're in those videos, so it now says that and shows you which numbers."),
        ("better", "What you approve and post teaches the AI which Shorts to look for."),
        ("fixed", "A Short you changed after making its video can't be approved until you make it again, even after a restart."),
        ("fixed", "Deleting a Short asks first. It used to happen on one click."),
    ]},
    {"version": "6.7.0", "date": "2026-12-22", "title": "A shorter menu and a simpler video page", "changes": [
        ("better", "The menu has five items instead of 15: Videos, Shorts, Livestreams, Graphics and Settings. Nothing was removed, and ⌘K still finds every screen."),
        ("new", "Each video has four steps: Plan, Cut, Package and Share. The bar at the top tells you what to do next and has the button for it."),
        ("better", "Title Lab, Thumbnail Lab and X threads are in the … menu on Videos and on each video. Rough cuts has its own button, and you can still start one without a video. Back returns you to the step you came from."),
        ("better", "Convert a video (it was called CFR Convert) is now in Settings."),
        ("better", "A video opens on the step it's at. New ideas open on Plan, like before."),
        ("fixed", "Ideas no longer count as scheduled videos, and videos without a ticker no longer count toward News."),
        ("fixed", "Shorts no longer says there's nothing waiting while it's still loading, and the list shows up seconds sooner after a restart."),
        ("fixed", "You can mark a video scheduled or published before it has a title or description. It used to stop with an error."),
        ("fixed", "Market Desk tells you when its brief is out of date."),
        ("fixed", "Ticker names are easy to read in light mode."),
        ("better", "Plainer names and labels across Videos, Shorts, Title Lab and search."),
    ]},
    {"version": "6.6.0", "date": "2026-12-22", "title": "New graphics planner at your usual pace", "changes": [
        ("better", "The newer graphics planner now gives you as many graphics as the current one, about one every 12 seconds. Before, it stopped at one every 40."),
        ("better", "It has 28 designs to choose from instead of 9, avoids using the same one twice in a row, and goes back to fill stretches that have none."),
        ("better", "With a Gemini key it now uses a model that has a free tier. Before, it needed a paid key."),
        ("better", "In Shorts it follows the pace you pick, the same as the current planner."),
        ("fixed", "If ClipCutter can't open the recording to check a graphic against your face, the plan still finishes."),
        ("new", "It's still off unless you choose v2 under Director version in Settings."),
    ]},
    {"version": "6.5.0", "date": "2026-12-22", "title": "You pick the Shorts", "changes": [
        ("new", "Shorts the AI finds now wait in Ideas for your yes or no. You can play the exact moment and read what's said before you decide."),
        ("new", "Say no with one click on the reason. The AI reads your past answers every time it looks for Shorts, so its picks should get closer to yours."),
        ("better", "Nothing is edited or rendered until you say yes. Before, every idea was edited and the top one or two were rendered."),
        ("better", "Searching the same recording again skips moments you've already answered."),
    ]},
    {"version": "6.4.1", "date": "2026-12-22", "title": "New clips save outside the Desktop", "changes": [
        ("fixed", "New clips save to the ClipCutter_Clips folder in your home folder, because macOS can block ClipCutter from using the Desktop. Clips already on your Desktop stay where they are."),
    ]},
    {"version": "6.4.0", "date": "2026-12-22", "title": "Clears up after you publish", "changes": [
        ("new", "A week after you publish a video, or mark a Short or clip as posted, its working files go to the Trash. Recordings, finished videos and pictures you uploaded stay."),
        ("new", "Settings lists what's already published and how much space each one uses, so you can pick what goes. Nothing already published moves until you say so."),
        ("better", "Taking a video out of Published puts its files back, as long as the Trash hasn't been emptied."),
        ("fixed", "Free Cache on a Rough Cut no longer deletes pictures you uploaded to it."),
    ]},
    {"version": "6.3.0", "date": "2026-12-22", "title": "Auto-Cut your marked moments", "changes": [
        ("new", "Auto-Cut: after a stream ends, the moments you marked are cut for you once YouTube has finished processing it. Turn it off with the Auto-Cut button on the Live Show page."),
        ("new", "If YouTube isn't ready it tries again later, with longer waits each time. If YouTube blocks downloads it stops and tells you."),
        ("new", "It waits while you're live, when less than 15 GB of disk space is free, and until you tick that your timestamps are on YouTube."),
        ("better", "Auto-Cut lines clips up with the exact start of the YouTube video, even if the show was started late."),
    ]},
    {"version": "6.2.0", "date": "2026-12-22", "title": "Fewer held graphics", "changes": [
        ("new", "When the planner makes up a quote for a long video, the graphic now uses the sentence you read there, credited to Fundamentals of Investing. \"Put it back\" restores the old wording."),
        ("new", "\"Use my words\" does the same for a held quote in a plan you already have."),
        ("better", "A number you didn't say is no longer held if it follows from two on the same graphic that you did, like $359M minus $211M. The sum is shown under the graphic."),
    ]},
    {"version": "6.1.0", "date": "2026-12-22", "title": "Version number and change log", "changes": [
        ("new", "The version number is at the bottom of the sidebar. Click it to see what changed in each update."),
        ("new", "An update can't be installed without a new version number and a note saying what changed."),
    ]},
    {"version": "6.0.1", "date": "2026-12-22", "title": "Planner shows every video", "changes": [
        ("fixed", "Older videos no longer disappear from the calendar and monthly counts once you have more than 40 cards."),
        ("fixed", "Automatic tests no longer run on your real app, where they were leaving blank cards and empty folders."),
    ]},
    {"version": "6.0.0", "date": "2026-12-22", "title": "New graphics look and fact check", "changes": [
        ("new", "Fact check: a graphic with a number or quote you didn't say or script is held back until you approve, edit or remove it."),
        ("new", "Cleaner navy and gold look for the graphics in long videos and Shorts, with easier-to-read dates on charts."),
        ("new", "Follow the money: a graphic that builds as you explain who is paying whom."),
        ("new", "Price target math: a graphic that builds as you work out a target."),
        ("new", "Moving exhibits: a screenshot can move to the line you're reading. \"Keep it still\" turns it off."),
        ("new", "A newer graphics planner that picks fewer moments and checks its own work. It's off unless you switch it on in Settings."),
    ]},
    {"version": "5.5.0", "date": "2026-12-21", "title": "Create Short, automatic live shows and a reliability check", "changes": [
        ("new", "Create Short: build a Short from your own footage."),
        ("new", "Live shows can be set up and ended automatically from your YouTube streams."),
        ("new", "WhatsApp alerts to your mod chat when a stream is scheduled or live."),
        ("new", "Optional sound design for Shorts. It's off unless you turn it on."),
        ("fixed", "Security and reliability fixes across the app after a full audit."),
    ]},
    {"version": "5.4.0", "date": "2026-12-18", "title": "Text-based Shorts editing and more graphics", "changes": [
        ("new", "Edit a Short by cutting and restoring words in its transcript."),
        ("new", "Text behind your head, slider reveals, counters and a live stock drawdown chart."),
        ("new", "Automatic check of how a finished Short looks."),
        ("better", "Shorts re-render much faster after a small change."),
        ("better", "Title Lab and Thumbnail Studio updated with newer YouTube title and thumbnail ideas."),
        ("fixed", "Shorts of 2 to 3 minutes no longer get cut off at 1:35."),
    ]},
    {"version": "5.3.0", "date": "2026-12-12", "title": "Thumbnail Studio and Shorts from full streams", "changes": [
        ("new", "Thumbnail Studio with a live canvas you can edit directly."),
        ("new", "Find Shorts in full livestreams of 2 to 4 hours."),
        ("new", "Compare Shorts layouts before rendering, and make covers for them."),
        ("better", "Rough Cut now leads into Packaging, then Shorts and X threads."),
        ("fixed", "Shorts made from several pieces no longer lose their sound."),
    ]},
    {"version": "5.2.0", "date": "2026-12-08", "title": "X threads and daily backups", "changes": [
        ("new", "Thread Library: draft X threads from your videos."),
        ("new", "Daily backups of your ClipCutter data."),
        ("new", "Bring in a Short you've already edited."),
    ]},
    {"version": "5.1.0", "date": "2026-12-07", "title": "Studio tools that run on your Mac", "changes": [
        ("new", "Background removal, image upscaling, voice clean-up and voice patching, all on your own computer."),
        ("new", "Overlays keep clear of your face, and clips can be reframed for Shorts in one click."),
        ("better", "Cuts and captions line up more closely with each word."),
    ]},
    {"version": "5.0.0", "date": "2026-12-06", "title": "Motion graphics, Title Lab and Thumbnail Lab", "changes": [
        ("new", "Motion graphics for long videos, planned from what you say and placed on the DaVinci Resolve timeline."),
        ("new", "Title Lab: Claude, Gemini and ChatGPT each suggest titles."),
        ("new", "Thumbnail Lab with AI thumbnail ideas."),
        ("new", "Month view, drag and drop, and a Kalshi ad count on the Planner."),
        ("better", "Scheduled cards move to Published by themselves on their date."),
    ]},
    {"version": "4.1.0", "date": "2026-12-02", "title": "New design, Planner and Producer", "changes": [
        ("new", "Redesigned app with light and dark modes."),
        ("new", "Planner with a weekly schedule and a daily market brief."),
        ("new", "Producer: go from an idea to a script, slides and a PDF."),
    ]},
    {"version": "4.0.0", "date": "2026-11-29", "title": "Rough Cut", "changes": [
        ("new", "Rough Cut: compares your recording with your script, removes dead space and repeated takes, and exports to DaVinci Resolve."),
        ("new", "Review the takes and pauses before you export."),
    ]},
    {"version": "3.2.0", "date": "2026-08-28", "title": "Better live clips", "changes": [
        ("new", "Merge nearby clips, reject clips, track what you've posted and pull a clip again with new times."),
        ("new", "Clip transcripts, with a ready-made prompt for turning one into a Short."),
        ("new", "Optional YouTube login to get past download blocks."),
    ]},
    {"version": "3.1.0", "date": "2026-07-16", "title": "One-click clips", "changes": [
        ("better", "Clips convert by themselves, and the folder opens when they're done."),
        ("better", "Simpler app with the old, unused screens removed."),
    ]},
    {"version": "3.0.0", "date": "2026-07-15", "title": "Live Show", "changes": [
        ("new", "Mark timestamps and clips while you stream, then get all the clips in one click."),
    ]},
    {"version": "2.0.0", "date": "2026-03-29", "title": "First version", "changes": [
        ("new", "Cut clips from your YouTube streams."),
    ]},
]

VERSION = RELEASES[0]["version"]


def as_json() -> dict:
    return {"ok": True, "version": VERSION, "releases": [
        {**r, "changes": [{"kind": k, "text": t} for k, t in r["changes"]]} for r in RELEASES]}
