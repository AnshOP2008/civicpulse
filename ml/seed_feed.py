"""Demo community feed: neighbours, posts (English, Hindi, Hinglish) about problems flagged or solved across
Hyderabad, likes, comments, and the inbox notifications those would have produced. Text-only (no stock photos):
people add real photos when they post. Called from seed_db.main()."""
import uuid
from datetime import timedelta

from app.core import clock
from app.core.security import hash_password
from app.models import Comment, Notification, Post, PostLike, Profile, RewardEvent
from app.refdata import wards

NEIGHBOURS = [
    ("anil", "Anil Rao", "en", "Madhapur"), ("swathi", "Swathi Reddy", "en", "Kondapur"),
    ("mahesh", "Mahesh Goud", "hi", "Uppal"), ("ayesha", "Ayesha Khan", "hi", "Tolichowki"),
    ("priya", "Priya Sharma", "en", "Gachibowli"), ("kiran", "Kiran Naidu", "en", "Miyapur"),
    ("sameer", "Sameer Siddiqui", "hi", "Malakpet"), ("divya", "Divya Varma", "en", "Ameerpet"),
]
# (author, kind, status, category, place/ward, text, days ago)
POSTS = [
    ("anil", "flagged", "open", "waste", "Madhapur", "Garbage has been dumped on the empty plot behind the Madhapur metro station for over a week. It smells and dogs are spreading it onto the road.", 0.2),
    ("mahesh", "flagged", "open", "drainage", "Uppal", "उप्पल रिंग रोड के पास नाली पूरी तरह जाम है। थोड़ी सी बारिश में भी पानी सड़क पर भर जाता है।", 0.5),
    ("priya", "solved", "solved", "greenery", "Gachibowli", "Our weekend group planted 40 saplings along the Gachibowli stadium road and set up a watering rota for the summer. Join us next Sunday at 7 am!", 1),
    ("ayesha", "flagged", "in_progress", "water", "Tolichowki", "टोलीचौकी में तीन दिन से नलों में मटमैला पानी आ रहा है। शिकायत दर्ज कर दी है, टीम ने आज जाँच शुरू की।", 1.4),
    ("kiran", "flagged", "open", "roads", "Miyapur", "Miyapur X roads par bada gaddha hai, kal raat do bikes gir gayi. Please be careful till it is fixed.", 2),
    ("swathi", "update", "open", "pollution", "Kondapur", "Air quality in Kondapur was in the 'Unhealthy for sensitive groups' range this morning. If you have asthma, maybe skip the outdoor walk today.", 2.3),
    ("sameer", "solved", "solved", "drainage", "Malakpet", "मलकपेट में जो नाली हर बारिश में उफनती थी, उसे आखिरकार साफ़ कर दिया गया। तीन बार शिकायत के बाद काम हुआ, सबका धन्यवाद!", 3),
    ("divya", "flagged", "open", "streetlights", "Ameerpet", "Four streetlights near the Ameerpet bus stop have been off for a week. The lane is pitch dark after 8 pm.", 3.5),
    ("anil", "solved", "solved", "water_bodies", "Madhapur", "Durgam Cheruvu clean-up done! 25 volunteers removed about 120 kg of plastic from the lake edge in two hours.", 4),
    ("mahesh", "update", "open", "flooding", "Uppal", "मौसम विभाग ने इस हफ़्ते भारी बारिश की चेतावनी दी है। निचले इलाकों वाले लोग गाड़ियाँ ऊँची जगह पर रखें।", 5),
    ("priya", "flagged", "open", "waste", "Gachibowli", "People keep burning dry leaves and plastic near the Gachibowli flyover every evening. The smoke is terrible for the kids in the nearby school.", 5.5),
    ("kiran", "solved", "solved", "roads", "Miyapur", "The broken footpath slab near Miyapur metro is finally replaced. Took 9 days after the complaint, but it's done properly.", 6),
    ("ayesha", "flagged", "open", "health", "Tolichowki", "Machhar bahut badh gaye hain Tolichowki mein, khaas kar ruke hue paani ke paas. Fogging kab hogi?", 7),
    ("swathi", "solved", "solved", "greenery", "Kondapur", "Converted the dead corner of our colony park into a small compost pit. All the dry leaves from the society now go there instead of the bin.", 8),
    ("divya", "update", "open", "heat", "Ameerpet", "Set up a free drinking water pot outside our shop near Ameerpet metro for delivery riders and auto drivers. Please refill if you pass by!", 9),
    ("sameer", "flagged", "open", "traffic", "Malakpet", "मलकपेट के सिग्नल पर ट्रैफ़िक लाइट दो दिन से बंद है, पीक टाइम में बहुत जाम लगता है।", 10),
    ("anil", "flagged", "in_progress", "sanitation", "Madhapur", "Community toilet near Madhapur market has no water supply. Raised a complaint; the sanitation team says a new pipe is coming this week.", 11),
    ("priya", "update", "open", "pollution", "Gachibowli", "Started a WhatsApp group for our lane to share bulk orders of vegetables in cloth bags. Already saved ~200 plastic bags this month.", 12),
    ("kiran", "flagged", "open", "waste", "Miyapur", "Construction debris dumped on the Miyapur nala bank again. It will block the flow when the rains come.", 13),
    ("mahesh", "solved", "solved", "greenery", "Uppal", "हमने उप्पल के सरकारी स्कूल में 15 फलदार पेड़ लगाए। बच्चे खुद उनकी देखभाल करेंगे।", 14),
    ("ayesha", "solved", "solved", "water", "Tolichowki", "Update: the muddy water problem in Tolichowki is fixed. A cracked pipe near the main road was replaced.", 15),
    ("divya", "flagged", "open", "water_bodies", "Ameerpet", "Someone is draining sewage into the small pond behind Ameerpet temple. The water has turned black.", 16),
    ("swathi", "update", "open", "flooding", "Kondapur", "Mapped the three spots in Kondapur that flood first every monsoon. Sharing with the RWA so we can push for drains before June.", 18),
    ("sameer", "flagged", "open", "roads", "Malakpet", "Malakpet market ke paas sadak ka ek hissa dhans gaya hai. Raat ko bilkul dikhai nahi deta.", 20),
    ("anil", "update", "open", "waste", "Madhapur", "Reminder: e-waste collection drive at Madhapur community hall this Saturday, 10 am to 2 pm. Old phones, chargers, batteries welcome.", 21),
    ("kiran", "solved", "solved", "streetlights", "Miyapur", "All lights on our Miyapur street are working again after the complaint. Night walks feel safe again.", 23),
    ("priya", "flagged", "open", "greenery", "Gachibowli", "Six old trees marked with red paint near Gachibowli junction. Does anyone know if they are being cut? We should ask for transplanting.", 25),
    ("mahesh", "flagged", "open", "power", "Uppal", "उप्पल में रोज़ शाम 6 से 8 बजे तक बिजली कटती है। ट्रांसफ़ॉर्मर से आवाज़ भी आती है।", 26),
    ("lakshmi", "flagged", "in_progress", "roads", "Kukatpally", "The service road next to Kukatpally bus depot has a long crack that is turning into a pothole. Reported it on the app; the roads team visited yesterday.", 0.8),
    ("imran", "flagged", "open", "water", "Charminar", "चारमीनार के पास पिछले दो दिनों से नलों में बदबूदार पानी आ रहा है। कई परिवारों ने शिकायत की है, कृपया पानी उबालकर पिएँ।", 0.4),
    ("bob", "solved", "solved", "streetlights", "Kondapur", "The dark stretch on our Kondapur lane finally has working lights again. Filed it on Monday, fixed by Thursday with a photo update from the officer.", 2.6),
    ("sunita", "update", "open", "heat", "LB Nagar", "Tip for the summer: our LB Nagar colony keeps a water pot and a shaded bench outside the community hall from 11 am to 4 pm. Anyone can use it.", 4.5),
    ("bob", "flagged", "open", "traffic", "Kondapur", "The zebra crossing near Kondapur school has faded completely. Kids cross there every morning; it needs repainting before the new term.", 6.5),
    ("sunita", "flagged", "open", "drainage", "LB Nagar", "LB Nagar ke chauraahe ke paas naali ka dhakkan toota hua hai. Raat mein koi bhi gir sakta hai, please dhyan rakhein.", 9.5),
]
COMMENTS = {
    "en": ["Same problem on our street too.", "Thanks for raising this!", "I added my support to the complaint.",
           "Great work, count me in next time.", "Did anyone hear back from the department?", "This is so helpful, thank you."],
    "hi": ["हमारी गली में भी यही हाल है।", "आवाज़ उठाने के लिए धन्यवाद!", "मैंने भी शिकायत में समर्थन जोड़ दिया।",
           "बहुत बढ़िया काम, अगली बार मैं भी आऊँगा।", "क्या विभाग से कोई जवाब आया?"],
}


def _ward(name):
    return next(w for w in wards() if w["name"] == name)


def seed_feed(db, rng, people: dict) -> int:
    """Every demo account signs in with its username as the password (demo data only)."""
    now = clock.now()
    users = {}
    for uname, name, lang, home in NEIGHBOURS:
        w = _ward(home)
        p = Profile(id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"demo:{uname}")), role="citizen", username=uname, name=name,
                    password_hash=hash_password(uname), preferred_language=lang, home_lat=w["lat"], home_lng=w["lng"], home_label=home)
        db.add(p)
        users[uname] = p
    users.update({k: v for k, v in people.items() if v.role == "citizen"})
    db.flush()
    everyone = list(users.values())
    n_posts = 0
    for uname, kind, status, cat, place, text, days in POSTS:
        author = users[uname]
        w = _ward(place)
        created = now - timedelta(days=days, hours=rng.uniform(0, 5))
        lang = "hi" if any("ऀ" <= ch <= "ॿ" for ch in text) else "en"
        post = Post(author_id=author.id, kind=kind, status=status, category=cat, text=text, language=lang,
                    lat=w["lat"] + rng.uniform(-0.004, 0.004), lng=w["lng"] + rng.uniform(-0.004, 0.004), place=place,
                    created_at=created, updated_at=created)
        db.add(post)
        db.flush()
        n_posts += 1
        db.add(RewardEvent(user_id=author.id, action_key=f"post:{post.id}", kind="solved" if kind == "solved" else "post",
                           points=10 if kind == "solved" else 5, created_at=created))
        fans = rng.sample([u for u in everyone if u.id != author.id], k=rng.randint(1, min(7, len(everyone) - 1)))
        for i, fan in enumerate(fans):
            t = created + timedelta(minutes=rng.randint(5, 600))
            db.add(PostLike(post_id=post.id, user_id=fan.id, created_at=t))
            db.add(Notification(user_id=author.id, type="like", post_id=post.id, actor_id=fan.id, link=f"/app/posts/{post.id}",
                                dedupe_key=f"like:{post.id}:{fan.id}", read=days > 2, created_at=t,
                                title={"original": f"{fan.name} को आपकी पोस्ट पसंद आई" if author.preferred_language == "hi" else f"{fan.name} liked your post",
                                       "en": f"{fan.name} liked your post", "lang": author.preferred_language},
                                body={"original": text[:120], "en": text[:120], "lang": author.preferred_language}))
        post.like_count = len(fans)
        for fan in rng.sample(fans, k=min(len(fans), rng.randint(0, 3))):
            c_lang = fan.preferred_language if fan.preferred_language in COMMENTS else "en"
            c_text = rng.choice(COMMENTS[c_lang])
            t = created + timedelta(minutes=rng.randint(10, 900))
            c = Comment(post_id=post.id, author_id=fan.id, text=c_text, created_at=t)
            db.add(c)
            db.flush()
            db.add(RewardEvent(user_id=fan.id, action_key=f"comment:{c.id}", kind="comment", points=2, created_at=t))
            db.add(Notification(user_id=author.id, type="comment", post_id=post.id, actor_id=fan.id, link=f"/app/posts/{post.id}",
                                read=days > 2, created_at=t,
                                title={"original": f"{fan.name} ने आपकी पोस्ट पर टिप्पणी की" if author.preferred_language == "hi" else f"{fan.name} commented on your post",
                                       "en": f"{fan.name} commented on your post", "lang": author.preferred_language},
                                body={"original": c_text, "en": c_text, "lang": c_lang}))
            post.comment_count += 1
    return n_posts
