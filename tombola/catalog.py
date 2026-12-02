"""The BREAKS chooser's built-in list: classic drum breaks, found on YouTube by name.

Each entry is (song, artist). Its name in the chooser is "Song - Artist"; the
search adds "drum break loop", which finds the short isolated-break uploads
rather than the whole record (breaks.py also skips anything 150 s or longer).
"""

BREAKS = (
    ("Amen Brother", "The Winstons"),
    ("Think (About It)", "Lyn Collins"),
    ("Funky Drummer", "James Brown"),
    ("Apache", "Incredible Bongo Band"),
    ("Impeach the President", "The Honey Drippers"),
    ("When the Levee Breaks", "Led Zeppelin"),
    ("Synthetic Substitution", "Melvin Bliss"),
    ("Ashley's Roachclip", "The Soul Searchers"),
    ("It's a New Day", "Skull Snaps"),
    ("The Big Beat", "Billy Squier"),
    ("Hot Pants", "Bobby Byrd"),
    ("Funky President", "James Brown"),
    ("Cold Sweat", "James Brown"),
    ("Give It Up or Turnit a Loose", "James Brown"),
    ("Get Up, Get Into It, Get Involved", "James Brown"),
    ("Mother Popcorn", "James Brown"),
    ("The Payback", "James Brown"),
    ("Soul Pride", "James Brown"),
    ("Sing Sing", "Gaz"),
    ("Kissing My Love", "Bill Withers"),
    ("Use Me", "Bill Withers"),
    ("Scorpio", "Dennis Coffey"),
    ("UFO", "ESG"),
    ("Nautilus", "Bob James"),
    ("Take Me to the Mardi Gras", "Bob James"),
    ("N.T.", "Kool & the Gang"),
    ("Bring It Here", "Wild Sugar"),
    ("Humpty Dump", "The Vibrettes"),
    ("Pot Belly", "Lou Donaldson"),
    ("Ode to Billie Joe", "Lou Donaldson"),
    ("Hook and Sling", "Eddie Bo"),
    ("Cissy Strut", "The Meters"),
    ("Look-Ka Py Py", "The Meters"),
    ("The Champ", "The Mohawks"),
    ("Assembly Line", "Commodores"),
    ("Galaxy", "War"),
    ("Hihache", "Lafayette Afro Rock Band"),
    ("Dance to the Drummer's Beat", "Herman Kelly"),
    ("Got to Get a Knutt", "New Birth"),
    ("Shack Up", "Banbarra"),
    ("Blind Alley", "The Emotions"),
    ("Funky Mule", "Ike Turner"),
    ("Tramp", "Lowell Fulsom"),
    ("Do the Funky Penguin", "Rufus Thomas"),
    ("Paul Revere", "Beastie Boys"),
    ("Rock Steady", "Aretha Franklin"),
    ("Theme from S.W.A.T.", "Rhythm Heritage"),
    ("Here Comes the Meter Man", "The Meters"),
    ("I Got the Feelin'", "James Brown"),
    ("Papa Was Too", "Joe Tex"),
)

CATALOG = tuple(f"{song} - {artist}" for song, artist in BREAKS)
_QUERIES = {f"{song} - {artist}": f"{artist} {song} drum break loop" for song, artist in BREAKS}


def query_for(name):
    """What to search for (or the file path) behind a chooser name."""
    return _QUERIES.get(name, name)
