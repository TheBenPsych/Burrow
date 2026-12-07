import { useEffect, useState } from "react";
import { Modal } from "./components/Modal";
import { IconHelp, IconX, Logo } from "./components/icons";
import { GlyphName, GlyphSvg } from "./components/glyphs";

function StepIcon({ icon }: { icon: TutorialStep["icon"] }) {
  return icon === "logo" ? <Logo /> : <GlyphSvg name={icon} />;
}

/** Built-in tutorials: every feature gets a short, plain-words walkthrough. Shown once, replayable from Help. */
export type TutorialStep = { icon: GlyphName | "logo"; title: string; text: string };
export type Tutorial = { id: string; title: string; about: string; icon: TutorialStep["icon"]; page?: string; steps: TutorialStep[] };

export const TUTORIALS: Tutorial[] = [
  {
    id: "welcome", icon: "logo", title: "Welcome to Burrow", about: "A two-minute tour of everything.", steps: [
      { icon: "logo", title: "Everything stays on your PC", text: "Burrow runs AI models on your own graphics card. Nothing you write or make is sent anywhere." },
      { icon: "box", title: "1. Get a chat model", text: "On the home screen, press Get it on the \"To start\" card. It picks models that fit your graphics card. Or just ask in a chat: \"get me a good chat model\"." },
      { icon: "chat", title: "2. Start chatting", text: "Press \"New chat\", pick a model with the button next to Send, and type. To chat with a character, click \"Blank chat\" in the box and pick one." },
      { icon: "palette", title: "3. Make characters", text: "Open Characters and press \"New character\". Type one sentence like \"a grumpy elf blacksmith\" and press \"Write it for me\"." },
      { icon: "image", title: "4. Make pictures", text: "Open Images, pick an image model, describe the picture and press Make. Burrow swaps the chat model out by itself so your PC never freezes." },
      { icon: "folder", title: "5. Keep stories together", text: "A project is a story world: shared instructions, a cast of characters, and notes every chat in it can see." },
      { icon: "help", title: "Help is always here", text: "Click your name at the bottom of the sidebar → Help and guides to replay this tour or any other guide." },
    ],
  },
  {
    id: "chat", icon: "chat", title: "Chatting", about: "Sending, regenerating, Continue, Think, Pictures and the memory ring.", page: "chat", steps: [
      { icon: "keyboard", title: "Type and send", text: "Type in the box and press Enter. Shift+Enter makes a new line. Press + to add files or pictures for the AI to look at; the cog next to it holds the modes (Think, Web, Pictures), the reply style, Research, Browser and your saved prompts." },
      { icon: "refresh", title: "Don't like a reply?", text: "Hover a reply and press the circle arrow to write a new one. Arrows under it switch between versions." },
      { icon: "play", title: "Cut off?", text: "If a long reply stops mid-sentence, press Continue and it carries on." },
      { icon: "bulb", title: "Think", text: "Burrow decides by itself when to think first (harder questions) and when to answer fast. To choose yourself, click the cog in the message box → Think first → Always or Off." },
      { icon: "image", title: "Pictures", text: "With a picture model, the AI can draw scenes (cog in the message box → Pictures to change that). Ask \"show me…\" or \"draw…\", or press the picture button under any reply to draw that moment." },
      { icon: "ring", title: "The memory ring", text: "The ring shows how full the AI's memory is. When it fills up, Burrow summarizes older messages by itself so the story can go on." },
      { icon: "chart", title: "Charts", text: "Attach a spreadsheet or CSV (or just type some numbers) and ask for a chart. The AI works the numbers out and draws a real chart in the reply. Copy data and Save picture are above each chart." },
      { icon: "search", title: "Research and past chats", text: "Pick Research behind the cog in the message box for a report with sources; press Word or PDF under it to keep it. With meaning search on (Settings → Chat), the AI also looks in your past chats by itself when they clearly fit." },
    ],
  },
  {
    id: "pictures", icon: "image", title: "Pictures in chat", about: "The AI can draw scenes and characters right in any chat.", page: "chat", steps: [
      { icon: "image", title: "The Pictures button", text: "Under every message box there's a Pictures button. When it glows, the AI can draw. Click it to turn it on or off for that chat." },
      { icon: "chat", title: "Just ask", text: "Type \"show me the tavern\" or \"draw her\". The picture appears inside the reply once the writing is done. In stories the AI may add one by itself at a big moment." },
      { icon: "refresh", title: "Redo and Draw this", text: "Press Redo under a picture to draw it again. Under any reply, the small picture button draws that part of the story." },
      { icon: "users", title: "People stay the same", text: "When the AI invents someone, Burrow writes down what they look like and uses it in every picture of them. Click Pictures to see \"People in this story\". There you can change a look." },
      { icon: "lock", title: "Keep someone for good", text: "A look is saved with its chat. Press \"Save to Characters\" next to a name to keep that person for every chat. Pressed Forget by mistake? Press Undo or Bring back." },
      { icon: "smile", title: "Your own characters", text: "Characters you made yourself keep the \"Appearance for pictures\" line from the Characters page. Lock their look there for the closest match." },
      { icon: "sparkles", title: "Face touch-up", text: "If someone is small in a picture, Burrow redraws their face in full detail after the picture is made. Click \"See it before\" under the picture to compare. You can switch this off in Settings." },
      { icon: "bulb", title: "Why it pauses", text: "Your chat model and image model take turns on the graphics card, so each picture adds a short swap. Untick \"Let the AI add pictures by itself\" (click Pictures) to draw only when you ask." },
    ],
  },
  {
    id: "director", icon: "clapper", title: "Director's note", about: "Steer the story without writing it in the chat.", page: "chat", steps: [
      { icon: "clapper", title: "Press Director", text: "Under the message box, press the Director button." },
      { icon: "pen", title: "Say where it should go", text: "Write a few words like \"A storm traps them in the tavern. Keep it tense.\" and press Save note." },
      { icon: "hidden", title: "It works quietly", text: "Every reply follows the note until you change or clear it. The AI never mentions it. The button glows while a note is on." },
    ],
  },
  {
    id: "characters", icon: "smile", title: "Characters", about: "Make, import and edit characters.", page: "characters", steps: [
      { icon: "sparkles", title: "One sentence is enough", text: "Press \"New character\", type an idea like \"a shy vampire librarian\" and press \"Write it for me\". A chat model must be loaded." },
      { icon: "note", title: "Check and change", text: "Burrow fills in the name, personality, first message and appearance. Change anything you like, then press Save." },
      { icon: "upload", title: "Bring your own", text: "Press \"Import\" and choose a character card (.png or .json) from SillyTavern, Chub or similar sites. The card art becomes their portrait." },
      { icon: "chat", title: "Chat with them", text: "Press Chat on a character, or pick them under the box on the home screen." },
      { icon: "box", title: "Share a character", text: "Open a character and press Share pack, then Download. The .burrowchar file holds their personality, look, outfits, trained look and voice. On another PC press Import and pick it: they look and sound the same there." },
    ],
  },
  {
    id: "locked-look", icon: "lock", title: "Locked looks", about: "Make a character look the same in every picture.", page: "characters", steps: [
      { icon: "tag", title: "Appearance tags", text: "Each character has appearance tags (hair, eyes, outfit). They're added word for word to every picture of them." },
      { icon: "dice", title: "Make test pictures", text: "Open a character, choose an image model under \"Locked look\" and press \"Make 4 pictures\"." },
      { icon: "lock", title: "Lock the best one", text: "Click the picture that looks right and press \"Lock this look\". Burrow saves that picture's model, style, LoRAs and seed." },
      { icon: "image", title: "Every picture matches", text: "From now on pictures of them reuse those settings and LoRAs, in Images and in stories. Press Unlock to start over." },
    ],
  },
  {
    id: "sounds", icon: "music", title: "Music, talking, skins and 3D", about: "Songs, sound effects, characters who talk, Minecraft skins and 3D figures.", page: "sounds", steps: [
      { icon: "download", title: "Get the engine once", text: "Open All tools (your name menu) → Music & sounds and press Get it. Songs and sound effects each have their own engine (about 10 GB each). You can keep using Burrow while it downloads." },
      { icon: "music", title: "Describe it", text: "Type an idea like \"a sad folk song about a fox, sung by a woman\" and press Make it. The AI writes the style and the lyrics for you. Untick Let the AI write it to type your own." },
      { icon: "timer", title: "It takes a minute", text: "A song is usually ready in under a minute. The chat model steps aside while it works and comes back after, so your PC never freezes." },
      { icon: "speaker", title: "Sound effects", text: "On the Sound effects tab, describe a sound (\"a heavy door creaking open\"). Each one has a .ogg for Minecraft button, the sound format Minecraft mods use." },
      { icon: "book", title: "Music for a story", text: "In a story chat, click the chat's name → Music for this story. The AI reads the story and writes a theme. It plays when you export the story as a visual novel." },
      { icon: "mic", title: "Make a character talk", text: "Under any picture in a chat, press Talk. The character says their line from the story in their own voice, lips in time. Pick Two people talking for a picture with two people, or Sing one of my songs. The first time, press Get it (a big one-time download)." },
      { icon: "shirt", title: "Minecraft skins and 3D figures", text: "Open a character with a locked look and press Minecraft skin / 3D figure (or press Skin / 3D on any picture in Images). Download the .png skin and add it in the Minecraft Launcher, or make a 3D figure and download it for Blender or a 3D printer." },
      { icon: "speaker", title: "Listen to anything", text: "On the Listen to anything tab, pick a PDF, Word file or e-book, paste a web link, or paste text, then press Make the MP3. Download it to listen on a walk or in the car." },
    ],
  },
  {
    id: "gameart", icon: "palette", title: "Game art and crash fixes", about: "Minecraft textures, sprite sheets for games, and finding out why Minecraft crashed.", page: "gameart", steps: [
      { icon: "palette", title: "A texture for your mod", text: "Open All tools → Game art. Pick Item or Block, type what it is (\"ruby ore in stone\") and press Make 4 tries. Burrow draws it with your picture model and turns it into real 16×16 pixel art." },
      { icon: "folder", title: "Put it in the mod", text: "Click the try you like. Pick your Code project and a file name, then press Put it in. It lands in the mod's own textures folder. Or press Download PNG." },
      { icon: "users", title: "Sprite sheets", text: "On the Sprite sheets tab, pick a saved character (they keep their look) or describe someone, list the poses, and press Make the sprite sheet. You get one PNG with every pose lined up, plus a frame list for game engines." },
      { icon: "box", title: "A whole set at once", text: "On the Texture sets tab, type a material (\"ruby\") and its colours, pick Gem or Metal and the parts, and press Make the set. Every texture shares one palette so they match. Pick your Code project and press Put all in: each lands with its Minecraft name." },
      { icon: "pen", title: "Fix a pixel, see it in 3D", text: "Under a texture press Edit pixels to change it by hand (Back to the original undoes it all). See it in 3D shows it on a spinning block or as a held item. Make it move turns it into an animated texture. From a picture… turns your own picture into a texture." },
      { icon: "play", title: "Test in Minecraft", text: "In Code, open your mod project and press Test in Minecraft. The first time takes 5-10 minutes (it gets Minecraft and Java). If the game crashes, Burrow reads the crash report and the coding helper fixes it. Then press Test again." },
      { icon: "lifebuoy", title: "Minecraft crashed?", text: "Open the crash-reports folder (or logs → latest.log) in your Minecraft folder. Paste the file into any chat, or into Game art → Fix a crash. Burrow names the mod to blame and gives numbered steps to fix it." },
    ],
  },
  {
    id: "browser", icon: "globe", title: "Browser use", about: "The AI clicks through web pages for you in a safe, locked browser.", page: "browser", steps: [
      { icon: "globe", title: "Give it a job", text: "Open All tools → Browser. Type what you want done on the web (\"find the newest Fabric version for 1.21 and what changed\") and press Start." },
      { icon: "window", title: "Watch it work", text: "Each step shows up as it happens: what it opened, clicked or typed, with a picture of the page. Press see the page on any step for a big picture. Stop any time." },
      { icon: "lock", title: "It's locked", text: "Every job gets a brand-new browser with none of your logins or passwords. It only opens public websites, can't download anything, and never types passwords or card numbers." },
      { icon: "hand", title: "You decide the big clicks", text: "Before it buys, pays, signs in, sends, posts or deletes anything it asks you. Press Allow or Skip. When it's done, read its answer with the pages it used, or press Talk about it in a chat." },
      { icon: "chat", title: "In any chat", text: "In a chat, click the cog in the message box → Browser. The AI uses the browser to find the answer, and skips risky clicks by itself. With a model that reads pictures, tick Let the AI see a picture of each page on the Browser page. Press Save to a project to keep what it found in a project's notes." },
    ],
  },
  {
    id: "training", icon: "sparkles", title: "LoRA training", about: "Teach Burrow one character's face for good.", page: "training", steps: [
      { icon: "lock", title: "Lock their look first", text: "Open the character in Characters, make 4 pictures and lock the one that looks right. Training copies that look." },
      { icon: "camera", title: "Practice pictures", text: "Open LoRA training, pick the character and press \"Make 24 practice pictures\". Burrow draws them in different poses and places." },
      { icon: "tag", title: "Other clothes (optional)", text: "Tick \"Learn them, not the outfit\" if you'll want them in other clothes. Tick \"Uncensored\" too only if you want nude scenes. Leave both off for a character who always wears the same thing." },
      { icon: "tag", title: "Untick the bad ones", text: "Click any picture with the wrong face, hair or clothes to leave it out. 15 to 30 good pictures is best." },
      { icon: "sparkles", title: "Start training", text: "Press Start training. It takes about 45 minutes. Chat and pictures pause meanwhile, and the bar at the top shows the time left. Cancel any time." },
      { icon: "smile", title: "Every picture matches", text: "When it's done the trained look is attached to the character. Every picture of them uses it by itself, in Images and in stories." },
    ],
  },
  {
    id: "projects", icon: "folder", title: "Projects", about: "Story worlds with a shared cast and notes.", page: "projects", steps: [
      { icon: "folder", title: "Make a project", text: "Open Projects and press \"New project\". Give it a name and instructions like \"Dark fantasy, slow burn\"." },
      { icon: "users", title: "Add the cast", text: "Add characters to the project. Every chat inside it knows who they are and how they look." },
      { icon: "note", title: "Notes", text: "Notes hold places, rules and facts. Switch one off to hide it from the AI without deleting it." },
      { icon: "folder", title: "Ask your folder", text: "On the project page, under Your folder, press Folder and pick a folder of your files (documents, PDFs, notes, code). In the project's chats the AI answers from them and says which file it found the answer in." },
      { icon: "refresh", title: "Keep it up to date", text: "Press Link a folder that stays up to date and pick the folder. Burrow reads new and changed files by itself before each answer. Under an answer, click a file name to open it at the part the AI used." },
      { icon: "download", title: "Share the whole story", text: "Press the download button on a project → Share the whole story. One .burrowstory file holds the chats, characters, lore and pictures. On another PC: Projects → Open a story file." },
      { icon: "books", title: "Chats are chapters", text: "Each chat in a project is a chapter. In a chat, click the chat's name at the top → \"Next chapter\": Burrow writes a recap into the notes and opens the next chapter." },
      { icon: "key", title: "Lore book", text: "Give a note keywords (like \"Vell, harbor\") and it's only sent to the AI when one of them comes up. Great for big worlds." },
      { icon: "users", title: "Story keeper", text: "In a story chat, click the chat's name at the top → \"Story keeper\". It lists what everyone is wearing, how they are and what has happened. Burrow updates it by itself every couple of replies so the AI doesn't forget." },
      { icon: "play", title: "Visual novel", text: "Click the chat's name → Export → Visual novel (.html), then Make the visual novel. Download the file and double-click it: it plays your story like a game, with the pictures as backgrounds, the characters on stage and every Retry as a choice. Tick Read every line aloud for voices." },
      { icon: "globe", title: "Story map", text: "Click the chat's name → \"Story map\". Paths shows every way the story went (each Retry keeps the old way) and lets you go back to one. Timeline lists what happened, People shows who likes or dislikes whom, and World map draws the story's world with its places pinned on it. Press Read the story first." },
      { icon: "image", title: "Make comic pages", text: "Export → \"Comic pages (.pdf)\". The story's pictures become comic pages with narration boxes from the story. Parts with no picture? Press Let the AI draw the missing panels. Untick pictures or change the words, then press Download PDF." },
      { icon: "play", title: "Make a picture move", text: "Under a finished picture in the story, press Make it move. After a few minutes it plays right there, looping, like a living illustration. You need a video model first: just say \"make it move\" and Burrow offers one." },
      { icon: "download", title: "Make an e-book", text: "Click the chat's name (or the download button on a project) → Export → \"E-book (.epub)\". It keeps the pictures and opens on phones and e-readers." },
    ],
  },
  {
    id: "group", icon: "users", title: "Group scenes", about: "Several characters in one chat.", page: "chat", steps: [
      { icon: "users", title: "Press Group", text: "Under the message box, press Group and tick two or more characters, then Start group scene." },
      { icon: "mask", title: "They take turns", text: "Each reply comes from one character, in their own voice. Name someone in your message (\"Mira, what do you think?\") and they answer." },
      { icon: "next", title: "Choose who's next", text: "Above the message box, pick who answers next, or leave it on Auto." },
      { icon: "chats", title: "Let them talk", text: "Press \"Let them talk\" and the next character speaks without you writing anything. Press it a few times to watch them chat." },
    ],
  },
  {
    id: "images", icon: "image", title: "Making pictures", about: "Models, styles, LoRAs and the gallery.", page: "image", steps: [
      { icon: "box", title: "Get an image model", text: "Use Recommended setups, or Models → Image models to search Civitai and Hugging Face." },
      { icon: "palette", title: "Pick a style", text: "Styles like Anime fill in good settings for you. Describe the picture in plain words and press Make." },
      { icon: "sliders", title: "LoRAs", text: "LoRAs add a character or style. Add one and move its slider: 0.8 is a good start." },
      { icon: "sparkles", title: "Not sure how to write it?", text: "Describe it in plain words and press \"Turn into a prompt\". The chat model rewrites it the way your image model likes (tags for anime models, sentences for Flux)." },
      { icon: "tag", title: "Known characters", text: "Anime models know thousands of characters by their exact tag, like \"albedo (overlord)\". Start typing a name in the picture box and pick it from the suggestions. In a chat, just name them with their series." },
      { icon: "brush", title: "Fix and improve", text: "Click a picture: \"More like this\" makes 4 more, \"Small changes\" tweaks it, \"Upscale 2×\" makes it bigger and sharper, and \"Fix an area\" redraws just the part you paint over, like a face or hands." },
      { icon: "pencil", title: "Change with words", text: "Click a picture → \"Change with words\" and type what should change, like \"make her jacket red\". \"Characters in a new scene\" at the top draws your characters somewhere new, copying their faces from their portraits. Both use the picture editor (a one-time download)." },
      { icon: "timer", title: "Queue", text: "Press Make as many times as you like. Pictures wait in line and show about how long is left." },
      { icon: "refresh", title: "Automatic swapping", text: "Burrow puts the chat model away while it draws and brings it back when you chat. The banner at the top shows what it's doing." },
    ],
  },
  {
    id: "artifacts", icon: "window", title: "Artifacts and pick lists", about: "Live web pages, diagrams, documents and choice buttons in chat.", page: "chat", steps: [
      { icon: "globe", title: "Ask for something to look at", text: "Ask for a web page, a small app or game, a mockup, a diagram, an SVG picture, a long document, or a page of ideas to choose from. Plain words are fine: \"Make me a web page for my bakery\"." },
      { icon: "window", title: "It appears live beside the chat", text: "A panel opens on the right. You see the code fill in while the AI writes, then the real thing, and you can click around in it. Click the card in the chat to open it again. Preview and Code switch the view." },
      { icon: "refresh", title: "Change it, flip between versions", text: "Say what to change, like \"make the header blue\". The AI writes a new version and keeps the old ones. The ‹ › arrows at the top of the panel flip between them. Copy, Download and Open in tab are next to them." },
      { icon: "pointer", title: "Pick with one click", text: "Sometimes the AI offers choices as buttons under its reply. Click one and it's sent for you. Idea pages in the panel can have their own Pick this buttons that work the same way. \"Something else…\" lets you type your own." },
      { icon: "refresh", title: "The right model for the job", text: "If the recommended Coding model is installed, Burrow can switch to it for building jobs and put your usual model back afterwards, with a banner while it swaps. Turn it on or off in Settings → Artifacts and building." },
      { icon: "lock", title: "Safe by design", text: "Pages run in a sealed box: no internet, and no way to touch your chats, files or the rest of Burrow. If you don't want any of this in a chat, turn it off in that chat's settings (click the chat's name at the top → Chat settings)." },
    ],
  },
  {
    id: "swaps", icon: "refresh", title: "Fast swaps and storage", about: "How Burrow switches models quickly, and where your files live.", page: "settings", steps: [
      { icon: "refresh", title: "One big model at a time", text: "Chat and picture models take turns on the graphics card, so each can use all of it. The bar at the top shows each swap with a timer." },
      { icon: "bolt", title: "Kept warm in RAM", text: "Burrow keeps the model you're not using in your PC's RAM, so swapping back takes seconds. It always leaves 3 GB free and lets go by itself if RAM gets low." },
      { icon: "chip", title: "Give it more RAM", text: "If Settings → Fast model swapping shows a tip, follow its five steps. (Only the Docker version needs this: the Windows app already uses all your RAM.)" },
      { icon: "drive", title: "Check your drive", text: "Settings → Storage shows where your models, pictures and chats are kept. Press Test speed to see how fast that drive is." },
      { icon: "truck", title: "Move to a faster drive", text: "Under Storage, open \"How to move everything to a faster drive\" for the steps. An NVMe SSD is fastest." },
    ],
  },
  {
    id: "memory", icon: "chart", title: "Memory and speed", about: "The memory bar, Free memory now, speed tests and favourites.", page: "models", steps: [
      { icon: "chart", title: "The memory bar", text: "The small line above your name at the bottom of the sidebar shows what is loaded and how full memory is. Click it to see your graphics card memory (VRAM) and normal memory (RAM). The coloured part is Burrow, grey is other apps." },
      { icon: "broom", title: "Free memory now", text: "Want to play a game? Click the memory line at the bottom of the sidebar, then \"Free memory now\". Burrow unloads the chat model and the image engine so the game gets your whole PC. Load the model again when you're back." },
      { icon: "timer", title: "Speed test", text: "In Models → My chat models, load a model and press \"Speed test\". It shows how many tokens (about ¾ of a word each) it writes per second. 8 or more is comfortable to read along." },
      { icon: "star", title: "Favourites", text: "Press the star next to a model to put it at the top of every model menu." },
      { icon: "bolt", title: "Faster replies", text: "Settings → Chat → Faster replies lets the AI guess a few words ahead and check them in one go. The reply is exactly the same, only quicker. It's on unless you turn it off." },
    ],
  },
  {
    id: "attach", icon: "upload", title: "Pictures and files in chat", about: "Show the AI a picture, or ask about a PDF or Word file.", page: "chat", steps: [
      { icon: "upload", title: "Attach", text: "Press Attach under the message box, or paste or drop a picture or file onto it. PDF, Word, Excel, PowerPoint, EPUB and text files work, up to 25 MB." },
      { icon: "image", title: "Pictures", text: "Models that can see look at your pictures. The first time, Burrow reloads the model with its picture reader, which takes a few seconds." },
      { icon: "download", title: "Picture reading", text: "In Models → My chat models, press Add picture reading on a model. It works when the model's Hugging Face page has a picture reader (an mmproj file)." },
      { icon: "book", title: "Long files", text: "Short files are read whole. For long ones, Burrow finds the parts that match your question, so ask specific questions for the best answers." },
    ],
  },
  {
    id: "about-you", icon: "smile", title: "About you", about: "Who you are in chats, what Burrow remembers about you, and quick buttons.", page: "settings", steps: [
      { icon: "smile", title: "Personas", text: "Settings → Chat → About you: give your name, or your character's name and looks. In stories the AI then knows which character is yours and won't write your lines for you." },
      { icon: "users", title: "One per chat", text: "Play different characters? Make a persona for each, and pick one in a chat's Settings (You are)." },
      { icon: "star", title: "Remember", text: "Press Remember at the top of a chat. Burrow suggests things about you from that chat, and you tick what to keep. Nothing is saved by itself, and Settings lets you change or forget anything." },
      { icon: "pen", title: "Write my line", text: "Stuck on what to say? Press Write my line under the message box. The AI writes your next message in your voice, and you can change it before sending. Type a hint first to steer it." },
      { icon: "bolt", title: "One-click replies", text: "Buttons like Keep going and Skip ahead sit above the message box in story chats. Change them in Settings → Chat → One-click replies." },
    ],
  },
  {
    id: "write", icon: "pen", title: "The Write page", about: "Write your own story with the AI as your editor.", page: "write", steps: [
      { icon: "book", title: "Your manuscript", text: "Open Write in the sidebar and press New story, or open a .txt or .md file. It saves by itself as you type." },
      { icon: "pen", title: "Ask for help", text: "Select a passage (or just click in a paragraph) and press Rewrite, Expand, Shorten, Fix mistakes or More dialogue. Or type what to change, like \"make her angrier\", and press Change it." },
      { icon: "star", title: "You decide", text: "The AI's version shows up beside your text. Press Use it to swap it in, Try again for another version, or Discard. Undo takes back the last change." },
      { icon: "sparkles", title: "Keep writing", text: "Press Keep writing and the AI writes the next few paragraphs from your cursor (or the end)." },
      { icon: "users", title: "Knows your world", text: "Pick a project at the top so the AI knows its characters and notes. In any chat, the download button has Open in Write, which turns that chat's story into a manuscript." },
    ],
  },
  {
    id: "compare", icon: "chart", title: "Compare two models", about: "Find out which model you like best, and let other apps use Burrow.", page: "models", steps: [
      { icon: "chart", title: "Side by side", text: "Models → Compare two models. Pick two models, type a message and press Compare. Burrow loads them one at a time, so each gets the whole graphics card, then puts your chat model back." },
      { icon: "star", title: "Blind test", text: "With Blind test on, the replies are called A and B until you vote, so you judge the writing, not the name. Your votes add up in the Scoreboard." },
      { icon: "users", title: "Try a character", text: "Pick a character under Talk to, to see which model plays them best." },
      { icon: "wrench", title: "Other apps", text: "Settings → Privacy → Let other apps use Burrow lets programs on this PC (like SillyTavern) use the loaded chat model. They need the address and key shown there. It's off until you turn it on." },
    ],
  },
  {
    id: "secure-phone", icon: "lock", title: "Secure phone connection", about: "Use Burrow on your phone over https.", page: "settings", steps: [
      { icon: "lock", title: "Why", text: "Phones call plain http \"not secure\", and then voice typing and Add to Home Screen don't fully work. Burrow also has a secure address for your phone." },
      { icon: "phone", title: "Once per phone", text: "Turn on Settings → Privacy → Use from your phone. Then on the phone, open that same card and tap Get Burrow's certificate, and follow the steps for iPhone or Android." },
      { icon: "star", title: "Then", text: "Open the https address the card shows (port 7443) and save it to your home screen. The certificate only works for home-network addresses, so it can't be misused for real websites." },
    ],
  },
  {
    id: "model-settings", icon: "sparkles", title: "Each model at its best", about: "Recommended settings per model, and no more repeated phrases.", page: "settings", steps: [
      { icon: "sparkles", title: "Recommended settings", text: "Every model is made to work best with its own settings. Burrow uses them by itself: Settings → Chat → Creativity shows which ones the loaded model is using." },
      { icon: "book", title: "Stories stay lively", text: "Story fine-tunes get Burrow's standard story settings, and story chats are never set colder than 0.7, so scenes don't go flat." },
      { icon: "refresh", title: "Stop repeating phrases", text: "In story and character chats, the AI is gently stopped from reusing runs of words it already wrote. Change where it's used in Settings → Chat, or per chat in the chat's own Settings." },
      { icon: "sliders", title: "Your own setting", text: "Prefer to choose? Pick \"My own setting for every model\" in Settings → Chat → Creativity, or set Creativity for just one chat in that chat's Settings panel." },
    ],
  },
  {
    id: "downloads", icon: "download", title: "Downloads and disk space", about: "Pause, resume and clean up.", page: "models", steps: [
      { icon: "pause", title: "Pause and resume", text: "Downloads run one at a time. Press Pause to stop one for now (nothing is lost) and Resume to carry on. \"Pause all\" stops everything, handy if you need your internet." },
      { icon: "queue", title: "Waiting in line", text: "Waiting downloads show their place in line, and running ones show how long is left." },
      { icon: "trash", title: "Space used and clean up", text: "Settings → Space used and clean up shows how much room Burrow takes and on what. Safe leftovers (old copies of Burrow, Docker's build files, unfinished downloads) clear in one click. Your own models, pictures and files are only deleted one by one, after a full list and a warning." },
    ],
  },
  {
    id: "privacy", icon: "key", title: "Backup, PIN and phone", about: "Keep your stories safe and private, and use Burrow from your phone.", page: "settings", steps: [
      { icon: "save", title: "Back up", text: "Settings → Backup and restore → Download backup. You get one .zip file with your chats, characters, projects, settings and pictures. Copy it to a USB stick or another drive now and then." },
      { icon: "restore", title: "Restore", text: "Same place: Choose a backup file, then Yes, restore it. Your installed models, PIN and phone setting stay as they are." },
      { icon: "lock", title: "PIN lock", text: "Settings → Privacy → Set a PIN. Anyone who opens Burrow needs it. Click your name at the bottom of the sidebar → Lock Burrow to lock it straight away." },
      { icon: "hidden", title: "Blur pictures", text: "Settings → Privacy → Blur pictures. Pictures stay blurry until you point at them or open them." },
      { icon: "phone", title: "Use from your phone", text: "Set a PIN, then Settings → Use from your phone. Burrow restarts once, then shows the address to type into your phone's browser." },
      { icon: "lifebuoy", title: "Forgot your PIN?", text: "Close Burrow (your name → Shut down). Click Start, type Reset Burrow PIN and press Enter, then click Yes. Open Burrow again: the PIN is gone and phone access is off." },
      { icon: "clipboard", title: "Something broke?", text: "Every red error box has a Copy for Claude button (also in Settings). Press it and paste into your chat with Claude. No chats, pictures or passwords are included." },
    ],
  },
  {
    id: "voice", icon: "speaker", title: "Voice", about: "Hear replies read aloud and talk instead of typing.", page: "settings", steps: [
      { icon: "box", title: "Install once", text: "Settings → Voice. Press Install next to Read aloud and/or Talk to type. They run on your processor, so your graphics card stays free." },
      { icon: "speaker", title: "Read aloud", text: "Press the speaker under any reply. Press it again to stop. Turn on \"Read every new reply out loud\" to hear replies as they arrive." },
      { icon: "mask", title: "A voice per character", text: "Characters → Edit → Voice for reading aloud. Pick a voice and speed, then press Try it. In group scenes everyone speaks in their own voice." },
      { icon: "sparkles", title: "Voices with feeling", text: "Settings → Voice → Voices with feeling → Install. Then in Characters → Edit → Voice pick a voice and a style like \"soft and sleepy\", or copy a voice from a short clip. It needs room on the graphics card; otherwise the normal voice reads." },
      { icon: "download", title: "Audiobooks", text: "Click the chat's name (or the download button on a project) → Export → Audiobook (.mp3). Tick \"Read it with feeling\" for the new voices and \"A voice for each person\" so every character speaks in their own voice. Press the chapter names to jump; it picks up where you stopped, even on your phone." },
      { icon: "mic", title: "Talk to type", text: "Press the microphone in the message box, speak, then press it again. Your words appear in the box so you can fix them before sending." },
      { icon: "phone", title: "On a phone", text: "Read aloud works on your phone too. Phones only allow the microphone on https pages, so use your phone keyboard's own mic button there." },
    ],
  },
];

const KEY = (id: string) => `burrow.tut.${id}`;
export function seen(id: string): boolean {
  try { return localStorage.getItem(KEY(id)) === "1"; } catch { return true; }
}
export function markSeen(id: string): void {
  try { localStorage.setItem(KEY(id), "1"); } catch { /* private window */ }
}
export function resetTutorials(): void {
  try { TUTORIALS.forEach((t) => localStorage.removeItem(KEY(t.id))); } catch { /* private window */ }
}
export const tutorial = (id: string) => TUTORIALS.find((t) => t.id === id);

export function TutorialModal({ id, onClose }: { id: string; onClose: () => void }) {
  const t = tutorial(id);
  const [i, setI] = useState(0);
  if (!t) return null;
  const s = t.steps[i];
  const last = i === t.steps.length - 1;
  const close = () => { markSeen(t.id); onClose(); };
  return (
    <Modal title={t.title} onClose={close}>
      <div className="tut-step">
        <div className="tut-icon" aria-hidden="true"><StepIcon icon={s.icon} /></div>
        <h3>{s.title}</h3>
        <p>{s.text}</p>
      </div>
      <div className="tut-dots" aria-label={`Step ${i + 1} of ${t.steps.length}`}>
        {t.steps.map((_, n) => <button key={n} className={n === i ? "on" : ""} onClick={() => setI(n)} aria-label={`Step ${n + 1}`} />)}
      </div>
      <div className="row">
        <button className="btn ghost" onClick={close}>Skip</button>
        <span className="grow" />
        {i > 0 && <button className="btn" onClick={() => setI(i - 1)}>Back</button>}
        <button className="btn primary" onClick={() => (last ? close() : setI(i + 1))}>{last ? "Done" : "Next"}</button>
      </div>
    </Modal>
  );
}

/** A small "new here?" card the first time a feature is opened. */
export function FirstTime({ id }: { id: string }) {
  const [hidden, setHidden] = useState(() => seen(id));
  const [open, setOpen] = useState(false);
  useEffect(() => { setHidden(seen(id)); }, [id]);
  const t = tutorial(id);
  if (!t || (hidden && !open)) return null;
  return (
    <>
      {!hidden && (
        <div className="first-time">
          <IconHelp className="ico" />
          <span><strong>New to {/LoRA/.test(t.title) ? t.title : t.title.toLowerCase()}?</strong> {t.about}</span>
          <button className="btn small primary" onClick={() => setOpen(true)}>Show me</button>
          <button className="icon-btn" title="Not now" aria-label="Not now" onClick={() => { markSeen(id); setHidden(true); }}><IconX className="ico" /></button>
        </div>
      )}
      {open && <TutorialModal id={id} onClose={() => { setOpen(false); setHidden(true); }} />}
    </>
  );
}

export function HelpPage() {
  const [open, setOpen] = useState<string | null>(null);
  const [reset, setReset] = useState(false);
  return (
    <>
      <div className="topbar"><h1>Help and guides</h1></div>
      <div className="page narrow">
        <p className="muted" style={{ marginTop: 0 }}>Short step-by-step guides for every part of Burrow. Each one also pops up the
          first time you open that feature.</p>
        <div className="tut-list">
          {TUTORIALS.map((t) => (
            <button key={t.id} className="tut-card" onClick={() => setOpen(t.id)}>
              <span className="tut-icon small" aria-hidden="true"><StepIcon icon={t.icon} /></span>
              <span className="grow"><strong>{t.title}</strong><span className="hint">{t.about}</span></span>
              <span className="faint">{t.steps.length} steps</span>
            </button>
          ))}
        </div>
        <div className="row" style={{ marginTop: 16 }}>
          <button className="btn" onClick={() => { resetTutorials(); setReset(true); }}>{reset ? "Tips will show again" : "Show all tips again"}</button>
        </div>
      </div>
      {open && <TutorialModal id={open} onClose={() => setOpen(null)} />}
    </>
  );
}
