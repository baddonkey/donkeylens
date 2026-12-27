"""The spoken script of the training video: one line per caption, lesson by lesson."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Lesson:
    """One recorded part. ``script`` holds one caption per line, in spoken order."""

    key: str
    title: str
    points: tuple[str, ...]
    script: str
    photo: str = "intro"

    @property
    def lines(self) -> list[str]:
        return [line.strip() for line in self.script.strip().splitlines() if line.strip()]


LESSONS: tuple[Lesson, ...] = (
    Lesson("welcome", "Welcome", (), """
        Welcome to the DonkeyLens training video.
        This is the complete guide. We'll go through every part of the app, step by step, using a small demo library.
        DonkeyLens finds your photos again. By their metadata, by what they show, or by your own tags and collections.
        Everything runs on your own computer, and your photos stay in the folders where they are today.
        Each lesson stands on its own, so feel free to pause, try things out, or jump straight to the topic you need.
    """),
    Lesson("vault", "Your encrypted database", (
        "Create a database", "What the passphrase protects", "What it does not protect"), """
        When you start DonkeyLens for the first time, it asks you to create a database.
        Choose a strong passphrase with at least twelve characters. Mix letters, numbers, and symbols.
        Type it once more to confirm.
        Please keep it somewhere safe, for example in a password manager. If it's lost, nobody can recover it.
        The passphrase encrypts your index: the metadata, the file paths, your thumbnails and previews, and the AI data.
        It does not encrypt your original photos, or the files you export. Those stay normal files.
        Click Create Database, and we're in.
        From now on, DonkeyLens asks for this passphrase each time you open it, and your library is there right away.
    """),
    Lesson("tour", "Finding your way around", (
        "Tabs and menus", "The Search tab", "The status bar"), """
        Let's take a quick look around, before we add any photos.
        Along the top are the tabs. Each one is a place for a certain job.
        Search and Browse are where you look at photos. Sets are your own collections.
        Duplicates and the Recycle Bin help you tidy up.
        Indexed Folders tells DonkeyLens where your photos are, Derivative Export prepares copies, and Settings holds the rest.
        Above the tabs is the menu bar. Select and Action work on many photos at once.
        In the Help menu you'll find the user manual, the open-source licenses, and the version you're running.
        The two buttons on the right are for tags: one to edit them, and one to copy them to other photos.
        And down here, the status bar tells you what's going on, on every tab.
    """, "castle"),
    Lesson("folders", "Adding and scanning folders", (
        "Add your folders", "Follow the progress", "Scan and Full Scan", "Switch a folder off"), """
        Everything begins with your folders. Open Indexed Folders.
        Click Add Folder, and pick a folder that holds photos or videos. Subfolders are included.
        A new folder is queued, and scanned right away.
        Here are the other albums of our demo library. You can add as many folders as you like.
        At the bottom you can follow each step. Indexing reads the metadata. Thumbnails and previews make viewing fast.
        Refresh Tags reads your own tags, and the AI scan learns what each picture shows.
        The very first AI scan may download the AI model. After that, it works without the internet.
        You don't have to wait here. You can keep searching while a scan runs, and you can cancel each step.
        And if you close the app in the middle of indexing, it continues the next time you unlock the database.
        When a folder is done, its badge says Indexed. Below, you see how many images it holds, and how many previews are ready.
        Later, when you've added or changed photos, click Scan. It only looks at what's new or different.
        Full Scan starts from scratch and rebuilds everything. You'll rarely need it, perhaps after updating ExifTool.
        The buttons at the top do the same for all folders, one after the other.
        With this switch, you can take a folder out of your searches for a while.
        Nothing is lost. Switch it on again, and the photos are back.
    """, "wildlife"),
    Lesson("expert", "Expert mode for folders", (
        "Run single steps", "Rebuild previews and AI data", "Remove a folder"), """
        Basic mode is all most people need. For more control, switch to Expert.
        Now, every step has its own button. Here, Scan and Full Scan only read the metadata.
        Refresh Tags reads the tag files next to your photos again. That's handy when they were changed outside the app.
        Clear Previews deletes the cached previews of a folder. Thumbnails, and of course your photos, are not touched.
        And Build Previews creates them again.
        AI Scan adds the AI data that is still missing. AI Full Scan calculates all of it again.
        While a step is running, its button turns into a Cancel button.
        Remove takes a folder out of DonkeyLens, together with its index. We'll cancel here, because we still need it.
        Remember: removing a folder never deletes your files from the disk.
        If a badge says Missing, the folder can't be found. Often it's just a drive that isn't connected.
    """, "castle"),
    Lesson("search", "Searching your library", (
        "Search by any metadata", "Filter by format, year and folder", "Sort the results"), """
        Now to the heart of the app: the Search tab.
        An empty search shows everything. The number next to Results tells you how many images were found.
        Each card shows the camera, the date, the size, and more. The long code is a fingerprint of the file's content.
        Type a word, and press Enter. DonkeyLens looks through all metadata: names, cameras, lenses, places, keywords.
        With two words, both must match. This finds the photos from Switzerland that were taken with a Sony camera.
        The small cross clears the search and shows all images again.
        Now let's narrow things down. These chips filter by file format. Here are only the videos.
        And All brings everything back.
        The little chart shows your photos by year. Click a bar to see just that year.
        Hold Shift and click a second bar, to select all the years in between.
        Click the cross next to the chart to clear the dates.
        With the folder filter, you search only in certain folders. You can tick several.
        The Scan button next to it looks for new photos in those folders, without leaving this tab.
        And you can sort: by date, by name, by path, or by file size. DonkeyLens remembers your choice.
        A double-click on the picture opens it in your usual photo viewer. A double-click on the text opens its folder.
        If the drive isn't connected, a red message tells you which folder is missing.
    """, "wildlife"),
    Lesson("syntax", "Precise searches", (
        "Phrases, OR and NOT", "Wildcards", "Tags, descriptions and text"), """
        Sometimes you want to be more precise. Rest the pointer on the question mark, and you'll see the whole search syntax.
        Put words in quotes to find an exact phrase.
        Write OR in capital letters, to find one thing or the other.
        NOT leaves something out. Here, golden eagles disappear from the list of birds in flight.
        A star stands for any ending. This finds everything that starts with S W I T Z.
        There are also special filters. Tags, colon, equals finds an exact tag, not just a similar word.
        Several tags, separated by commas, must all be there.
        Description looks inside descriptions, even in the middle of a word.
        And with Text and Text Not, you search everything except the tags.
        You can combine all of these with AND and OR, and with brackets in the normal search.
        If a search can't be understood, DonkeyLens tells you, and you can simply correct it.
    """, "castle"),
    Lesson("details", "Preview and metadata", (
        "Zoom and compare", "Copy and save", "Search in the metadata", "Show the place on a map"), """
        Click a result, and you'll see the photo, with all its details below.
        To zoom, hold Control and turn the wheel, or pinch on a touchpad. On a Mac, hold Command. Sixteen times is the limit.
        Drag to move around, and double-click to see the whole picture again.
        Normally, you're looking at a cached preview, because it opens quickly. Show Original loads the full file.
        The green or orange dot tells you which one you're seeing.
        Copy puts the picture on the clipboard.
        The white arrow saves the preview as a JPEG or PNG file. The orange arrow saves an exact copy of the original.
        Right-click the picture for the same actions. If a thumbnail or preview ever looks wrong, you can recreate it here.
        Below the results is the complete metadata, just as ExifTool reads it.
        Open the find bar with Control F, or Command F on a Mac, and type what you're looking for.
        F3 jumps to the next match. On a Mac, that's Command G.
        On the right, the same information is a simple table, in alphabetical order.
        Some photos know where they were taken. Then a small bar appears, with links to three map services.
        A click opens the place in your web browser.
    """, "wildlife"),
    Lesson("ai", "AI and Hybrid search", (
        "Describe what you see", "Fine, Normal and Broad", "Combine metadata and meaning"), """
        So far, we've searched for words. But what if you only remember what the picture looked like?
        Switch from EXIF to AI, and simply describe it.
        A castle by a lake. None of these words has to be in the metadata.
        The AI looks at the pictures themselves, and it runs entirely on your computer.
        The best matches come first. With these three buttons, you decide how strict the search is.
        Fine shows only the closest matches. Broad also shows photos that are loosely related.
        If you find nothing, try Broad, or describe the picture in more detail.
        Your filters for folders, years, and formats work here too.
        The third mode, Hybrid, brings both worlds together. It finds photos by metadata, or by what they show.
        A photo that matches in both ways moves up the list. That's what sorting by relevance means.
        And if you want both to be true, write the visual part like this: ai, colon, equals, and then your description in quotes.
        Now, only Sony photos appear, and only those that show a bird in the snow.
    """),
    Lesson("image", "Searching with a picture", (
        "Find similar photos", "Use a picture from anywhere", "Combine picture and text", "Partial matches"), """
        You can also search with a picture instead of words.
        The quickest way is Find Similar. Select a photo, and click the button above the preview.
        The photo is now your reference. You see it here, below the search field, and the most similar photos are listed.
        You can click through the results. The reference stays the same.
        It has its own precision. Fine finds almost the same picture. Broad finds a similar mood or subject.
        Turn on Partial, and DonkeyLens also compares parts of the reference. For example, one person from a group photo.
        You can even add words. Then, a photo must match both the text and the picture.
        The cross removes the reference, and your words stay.
        To search with a picture that is not in your library, click the camera.
        Choose a file, drop a picture here, or paste one from the clipboard. Use Preview takes the photo you're looking at.
        Your picture is never uploaded, and it's not added to your library.
        This works in AI and in Hybrid mode, and even with videos and RAW files.
    """, "wildlife"),
    Lesson("browse", "Browsing by folder", (
        "Walk through your folders", "Use the keyboard", "Jump between Browse and Search"), """
        If you'd rather look through your folders, open the Browse tab.
        On the left are all your folders, with the number of images in each one.
        Click a folder to see what's inside. Subfolders are listed below their parent.
        The arrow keys take you from photo to photo, and Page Up and Page Down move faster.
        The preview, the metadata, and the map links work just like in Search.
        Videos show a still image from the clip.
        You can also jump straight here from a search. Every search result has a small Browse button.
        It opens the folder of this photo, and selects it. So you see what else you took that day.
        And with this button, you go back to your search, exactly as you left it.
    """, "castle"),
    Lesson("marking", "Marking photos and bulk actions", (
        "Mark photos", "Work with the selection", "Export metadata", "Move photos to the Recycle Bin"), """
        Many things in DonkeyLens work on several photos at once. For that, you mark them.
        Tick the small box on a card. Or select a photo, and press the space bar.
        Marks are remembered. They survive a new search, another tab, and even a restart.
        This little chip counts your marked photos. Click it, to see only those.
        Click it again to see everything.
        The Select menu marks all results of the current search, removes the marks, or turns the selection around.
        It can also find images without a thumbnail. Those are often damaged files.
        The Action menu then does something with them. Export Metadata writes all details into a JSON file.
        If nothing is marked, it takes all current results.
        Generate Tagged Derivatives makes copies for sharing. That gets its own lesson.
        And here, you can move marked photos to the Recycle Bin of DonkeyLens.
        To protect you from accidents, you have to type the number of photos before you can continue.
        The photo has now left its folder. But if that was a mistake, just click Undo, down here.
        And it's back, right where it was.
    """, "wildlife"),
    Lesson("sets", "Image Sets", (
        "Build a collection", "Search inside a set", "Save a filter with a set", "Save a Hybrid search"), """
        An Image Set is a collection, like an album. It only remembers which photos belong to it. No file is copied or moved.
        Open the Sets tab, click the plus, and give your set a name.
        Now choose what to add. The selected image, all marked images, the current search results, or a whole folder.
        We take our two marked photos, and click Add.
        Remove takes a photo out of the set. The photo itself is not deleted.
        This button opens the photo in Search, with the set as a filter.
        There, you can choose the set yourself: one set, all sets, or Ignore for no filter.
        A set can also have its own filter. Save Current Search takes over what you've just searched for.
        Or click Edit Filter, and build the conditions yourself. By text, folder, file type, date, or any metadata field.
        Groups with All and Any let you combine them freely.
        A filter never changes the set on its own. Add Matches adds the photos that fit.
        Replace Members keeps only those that fit. So after a new scan, one click brings your set up to date.
        And there's one more thing. Run a Hybrid search, and Save View remembers all of it, together with this set.
        Later, Restore View brings your search back.
        You can rename a set, or delete it. Your photos and their tags always stay.
    """, "castle"),
    Lesson("tagging", "Tags and descriptions", (
        "Add tags and a description", "Leave out old keywords", "Copy tags to many photos"), """
        Now let's add something of our own. Select a photo, and open the tagging panel, with this button or with Control T.
        On the left are the tags. At the top are keywords that were already inside the file. This photo came with three of them.
        Below, you add your own. Type a tag, and press Enter or click Add.
        The minus button removes a tag from this photo.
        DonkeyLens remembers your tags. Next time, just click a suggestion, and the spelling is always the same.
        On the right, you can write a description. Press Shift and Enter for a new line. Save stores it.
        At the bottom you see the result: the tags and the description that an exported copy will carry.
        You don't like an old keyword? Click it, and it's crossed out. It will be left out of your copies.
        In the same way, you can ignore all existing tags, or the old description.
        Your original photo never changes. DonkeyLens keeps all this in a small text file next to it, called a sidecar.
        If you move a photo yourself, move its sidecar too. And remember that sidecars are not encrypted.
        Often, several photos need the same tags. The second button opens the copy panel.
        Choose where the tags should go: to marked images, to the current results, or to one of your sets.
        Add keeps what's already there. Replace overwrites it, and asks you first.
        The description has its own button below, and works the same way.
        And of course, your new tags can be searched right away.
    """, "wildlife"),
    Lesson("export", "Exporting copies", (
        "Prepare export flavours", "Choose the metadata", "Export a set or a search"), """
        When you want to share photos, DonkeyLens makes copies for you. We call them derivatives.
        On the Derivative Export tab, you prepare your formats. Each one is called a flavour.
        Some are already here: the original file, JPEG and PNG for the web, a small thumbnail, and a TIFF for your archive.
        Click one to change it. The suffix is added to the file name, so that you can tell the copies apart.
        Below, you choose the format, the maximum size, and the quality.
        Metadata is important. None removes everything it can. Original keeps what was in the file.
        And Custom writes your own tags and descriptions, just as you saw them in the tagging panel.
        You can duplicate a flavour, delete it, change the order, or bring back the default ones.
        Now to the export. Go to a set, or to a search, and open the Action menu.
        You can export all current results, or only the marked images. On the Sets tab, that means the current set.
        Choose a folder for the copies. It has to be outside of your indexed folders.
        If you like, DonkeyLens rebuilds your folder structure there.
        Then tick the flavours you need. The preview shows the file names before you start.
        Click Export, and that's it. Files that already exist are skipped, never overwritten.
        If something goes wrong with a file, you'll find a report in the export folder.
    """),
    Lesson("duplicates", "Finding duplicates", (
        "Three ways to find copies", "Compare and decide", "Apply your decisions"), """
        Over the years, copies pile up. The Duplicates tab helps you find them.
        First, choose where to look: in all folders, in some of them, or in your image sets.
        Then, how to look. Exact finds files that are completely identical.
        Likely finds the same picture in another size or quality. You can choose how strict it is.
        Visual uses the AI, and also finds pictures that only look alike. The number is a similarity, not a probability.
        For large groups, raise the number of candidates to find more matches. Now, start the scan.
        On the left are the groups. You can show only one kind of match, or only the ones that are still open.
        Let's open the castle. There are three versions of this photo.
        The left one is the reference, and it's always kept. DonkeyLens suggests the one with the highest resolution.
        If you prefer another one, click Use as Reference.
        Zoom into one picture, and the other one follows. That makes it easy to compare the details.
        Now decide for each picture: Keep, or Move to Bin.
        Keep All is for a group where every photo matters. And Skip leaves a group for another time.
        This one goes. The next one opens by itself, and it can go, too.
        So far, nothing has happened to your files. Only when you click Apply Reviewed, the app gets ready to move them.
        You'll see a complete list of what goes, and what stays. Check it, and confirm.
        Take your time with pictures that only look similar. They're often not duplicates at all.
        Your decisions are saved. You can close the app, and go on tomorrow. Reset Review starts over.
    """, "castle"),
    Lesson("bin", "The Recycle Bin", (
        "Look before you decide", "Restore files", "Delete for good"), """
        Everything you remove lands here, in the Recycle Bin of DonkeyLens. It's not the one from your computer.
        You see where each file came from, when it was removed, and when it will expire.
        Search by name or folder, or show only what came from the duplicate review.
        Restore brings a file back to its old place.
        You can also restore it with a new name, or into another folder. Existing files are never overwritten.
        And if the folder is indexed, the photo is back in your searches, too.
        To delete files for good, tick them, and click Delete Selected Permanently.
        Again, you type the number to confirm. This step can't be undone.
        Empty Recycle Bin does this with everything that's left.
        After thirty days, files are removed automatically. You can change that in the settings.
        The files in here are encrypted. But the bin is not a backup, so please keep one of your photos.
    """, "wildlife"),
    Lesson("mcp", "Working with AI assistants", (
        "Switch on the MCP server", "Connect your assistant", "What it can and cannot do"), """
        If you use an AI assistant, it can help you with tags and descriptions. This is optional, and it's off by default.
        In the settings, look for MCP Interface. MCP is a common way to connect assistants with apps.
        Switch it on, and copy this address into your assistant.
        The assistant can then see the selected photo, read your sets, and write tags and descriptions, even for many photos.
        It can also decide which old keywords are left out of your copies.
        It can't change your original files, and it can't create or delete sets.
        It only works while DonkeyLens is open and unlocked.
        Keep the host address as it is. There's no separate login, so another address could open it to your network.
        And keep in mind: if your assistant runs in the cloud, it receives the photos and details it asks for.
        When you don't need it anymore, just switch it off.
    """, "castle"),
    Lesson("settings", "All the settings", (
        "Duplicates and Recycle Bin", "Speed, previews and formats", "Theme and language",
        "Password and reset"), """
        Let's go through the settings, from top to bottom.
        First, the defaults for finding duplicates. They're the same options that you've seen on the Duplicates tab.
        Next, how long files stay in the Recycle Bin. Seven, thirty, or ninety days, or until you empty it yourself.
        Worker Threads sets how many files are read at the same time. More is faster, but it keeps your computer busier.
        A larger preview size shows more detail, and needs more space. It applies to previews you build from now on.
        This list is about very large or unusual images. You can leave it as it is.
        For the JSON export, you can choose a layout that's easier to read.
        The blacklist skips files and folders by name. A star stands for any text. It counts from the next scan.
        The theme follows your system, or is always light or dark.
        DonkeyLens speaks English, German, French, Italian, and Romansh. Restart the app after changing the language.
        With Check, you can see if ExifTool is there. Without it, nothing can be indexed.
        The media tools are needed for exporting copies.
        Here, you can switch tagging off, and decide how descriptions are written into copies.
        AI Features can be switched off completely. And if your computer supports it, a graphics card can speed things up.
        Here, you change your password. You need the current one, and your thumbnails are kept.
        And finally, Reset Database. It clears the whole index, so be careful. Your photos and your sidecar files stay.
    """),
    Lesson("tips", "Shortcuts and good habits", (
        "Useful keys", "Several libraries", "Backups"), """
        To finish, a few tips for every day.
        The arrow keys move through your results. The space bar marks a photo.
        Control F searches in the metadata, and Control T opens the tags. On a Mac, use the Command key.
        You can have more than one library, for example for work and for your holidays.
        Start DonkeyLens from the command line, with the option D B, and a name. Each library has its own passphrase.
        By default, your data is in a folder called dot DonkeyLens, inside your home folder.
        Back up that whole folder, and not just the database file. Your keys and the Recycle Bin live there, too.
        And of course, back up your photos, together with the sidecar files.
    """, "wildlife"),
    Lesson("outro", "Goodbye", (), """
        That was the full tour of DonkeyLens. You now know every part of it.
        The best way to learn is to start small. Add one folder, scan it, and search for something you remember.
        You'll find more details in the user manual, in the Help menu.
        Thank you for watching, and have fun with your photos.
    """),
)

TRAINING_LINES: dict[str, str] = {
    f"{lesson.key}.{number:02d}": line
    for lesson in LESSONS for number, line in enumerate(lesson.lines, 1)
}
