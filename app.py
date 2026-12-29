import csv
import io
from datetime import datetime, timedelta, timezone

import requests
import streamlit as st

API_URL = "https://www.googleapis.com/youtube/v3"

DEFAULT_KEYWORDS = """Affair Relationship Stories
Reddit Update
Reddit Relationship Advice
Reddit Relationship
Reddit Cheating
AITA Update
Open Marriage
Open Relationship
X BF Caught
Stories Cheat
X GF Reddit
AskReddit Surviving Infidelity
GurlCan Reddit
Cheating Story Actually Happened
Cheating Story Real
True Cheating Story
Reddit Cheating Story
R/Surviving Infidelity
Surviving Infidelity
Reddit Marriage
Wife Cheated I Can't Forgive
Reddit AP
Exposed Wife
Cheat Exposed"""


class YouTubeError(Exception):
    """Simple error. Is mein API key kabhi nahi hoti."""

    pass


def api_get(endpoint, params, api_key):
    """YouTube API ko call karo. Error aye to saaf message do."""
    params = dict(params)
    params["key"] = api_key
    try:
        response = requests.get(f"{API_URL}/{endpoint}", params=params, timeout=30)
    except requests.RequestException:
        raise YouTubeError("Internet ya YouTube se connection ka masla hai. Thori dair baad phir try karein.")

    if response.status_code == 200:
        return response.json()

    # Error ki wajah parho, lekin API key kabhi mat dikhao.
    reason = ""
    try:
        errors = response.json().get("error", {}).get("errors", [])
        if errors:
            reason = errors[0].get("reason", "")
    except ValueError:
        pass

    if reason in ("quotaExceeded", "dailyLimitExceeded"):
        raise YouTubeError("Aaj ki API quota khatam ho gayi hai. Kal phir try karein. Jo results mil gaye hain wo neeche hain.")
    if reason in ("keyInvalid", "badRequest") or response.status_code == 400:
        raise YouTubeError("API key ghalat lagti hai, ya YouTube Data API v3 enable nahi hai. Key dobara check karein.")
    if response.status_code == 403:
        raise YouTubeError("YouTube ne request rok di hai. API key aur quota check karein.")
    raise YouTubeError(f"YouTube API error aya hai (code {response.status_code}). Thori dair baad phir try karein.")


def chunks(items, size=50):
    """List ko 50, 50 ke groups mein toro."""
    for i in range(0, len(items), size):
        yield items[i:i + size]


def search_videos(api_key, keywords, days, progress, found):
    """Har keyword search karo. Duplicate video sirf ek dafa rakho.

    found dictionary bahir se ati hai aur yahi bharti hai. Agar beech mein
    error a jaye to jo videos mil chuki hain wo bahir bhi mehfooz rehti hain.
    """
    published_after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    for index, keyword in enumerate(keywords, start=1):
        progress.progress(index / len(keywords), text=f"Search ho raha hai: {keyword}")
        data = api_get(
            "search",
            {
                "part": "snippet",
                "type": "video",
                "q": keyword,
                "order": "viewCount",
                "maxResults": 50,
                "publishedAfter": published_after,
            },
            api_key,
        )
        for item in data.get("items", []):
            video_id = item.get("id", {}).get("videoId")
            if video_id and video_id not in found:
                found[video_id] = keyword
    return found


def get_video_details(api_key, video_ids):
    """Video ki details lo. Jawab video ID se match karo, list order se nahi."""
    videos = {}  # video_id -> details
    for group in chunks(video_ids):
        data = api_get(
            "videos",
            {"part": "snippet,statistics", "id": ",".join(group)},
            api_key,
        )
        for item in data.get("items", []):
            videos[item["id"]] = item
    return videos


def get_channel_details(api_key, channel_ids):
    """Channel ki details lo. Jawab channel ID se match karo, list order se nahi."""
    channels = {}  # channel_id -> details
    for group in chunks(channel_ids):
        data = api_get(
            "channels",
            {"part": "snippet,statistics", "id": ",".join(group)},
            api_key,
        )
        for item in data.get("items", []):
            channels[item["id"]] = item
    return channels


def build_results(found, videos, channels, max_subscribers):
    """Sirf chhote channels rakho. Hidden subscriber count walay chor do."""
    rows = []
    for video_id, keyword in found.items():
        video = videos.get(video_id)
        if not video:
            continue
        channel_id = video["snippet"]["channelId"]
        channel = channels.get(channel_id)
        if not channel:
            continue

        stats = channel.get("statistics", {})
        if stats.get("hiddenSubscriberCount"):
            continue
        subscribers = int(stats.get("subscriberCount", 0))
        if subscribers >= max_subscribers:
            continue

        views = int(video.get("statistics", {}).get("viewCount", 0))
        rows.append(
            {
                "Title": video["snippet"]["title"],
                "Channel": channel["snippet"]["title"],
                "Views": views,
                "Subscribers": subscribers,
                "Keyword": keyword,
                "Link": f"https://www.youtube.com/watch?v={video_id}",
            }
        )

    rows.sort(key=lambda row: row["Views"], reverse=True)
    return rows


def rows_to_csv(rows):
    output = io.StringIO()
    writer = csv.DictWriter(
        output, fieldnames=["Title", "Channel", "Views", "Subscribers", "Keyword", "Link"]
    )
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def main():
    st.set_page_config(page_title="YouTube Viral Topics Tool", layout="wide")
    st.title("YouTube Viral Topics Tool")
    st.write("Chhote channels ki recent zyada views wali videos dhundhein.")

    # API key pehle Streamlit Secrets se lo. Na mile to password box dikhao.
    api_key = ""
    try:
        api_key = st.secrets.get("YOUTUBE_API_KEY", "")
    except Exception:
        api_key = ""
    if not api_key:
        api_key = st.text_input("YouTube API Key", type="password")

    days = st.slider("Kitne din peeche search karein?", min_value=1, max_value=30, value=5)
    max_subscribers = st.number_input(
        "Maximum subscribers (is se kam walay channels)", min_value=1, value=3000, step=100
    )
    keywords_text = st.text_area(
        "Keywords (har line par ek keyword)", value=DEFAULT_KEYWORDS, height=300
    )

    if st.button("Search Shuru Karein", type="primary"):
        keywords = [line.strip() for line in keywords_text.splitlines() if line.strip()]
        if not api_key:
            st.error("Pehle API key likhein, ya Streamlit Secrets mein YOUTUBE_API_KEY add karein.")
        elif not keywords:
            st.error("Kam az kam ek keyword likhein.")
        else:
            progress = st.progress(0, text="Search shuru ho raha hai...")
            found = {}
            try:
                search_videos(api_key, keywords, days, progress, found)
                progress.progress(1.0, text="Video aur channel ki details aa rahi hain...")
                videos = get_video_details(api_key, list(found.keys()))
                channel_ids = list(
                    {video["snippet"]["channelId"] for video in videos.values()}
                )
                channels = get_channel_details(api_key, channel_ids)
                rows = build_results(found, videos, channels, int(max_subscribers))
                # Results session mein rakho, taake CSV download ke baad bhi rahein.
                st.session_state["rows"] = rows
            except YouTubeError as error:
                st.error(str(error))
                # Quota ya error ke baad bhi jo results mil gaye hain, wo rakho.
                if found:
                    try:
                        videos = get_video_details(api_key, list(found.keys()))
                        channel_ids = list(
                            {video["snippet"]["channelId"] for video in videos.values()}
                        )
                        channels = get_channel_details(api_key, channel_ids)
                        st.session_state["rows"] = build_results(
                            found, videos, channels, int(max_subscribers)
                        )
                    except YouTubeError:
                        pass
            finally:
                progress.empty()

    rows = st.session_state.get("rows")
    if rows is not None:
        st.subheader(f"Results: {len(rows)} videos")
        if rows:
            st.dataframe(
                rows,
                column_config={
                    "Link": st.column_config.LinkColumn("Video Link", display_text="Video Kholein"),
                    "Views": st.column_config.NumberColumn("Views", format="%d"),
                    "Subscribers": st.column_config.NumberColumn("Subscribers", format="%d"),
                },
            )
            st.download_button(
                "CSV Download Karein",
                data=rows_to_csv(rows),
                file_name="youtube_viral_topics.csv",
                mime="text/csv",
            )
        else:
            st.info("Koi video nahi mili. Din barhayein, subscriber limit barhayein, ya keywords badlein.")


if __name__ == "__main__":
    main()
