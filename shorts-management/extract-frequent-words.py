import os
import re
import json
import sys
from collections import Counter

# Add parent directory to path for shared imports
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from shared.youtube_auth import YouTubeAuth

def clean_text(text):
    text = text.lower()
    text = re.sub(r"[^\w\s#\-]", "", text)
    return text.strip()

def main():
    youtube = YouTubeAuth().get_authenticated_service()

    channel = youtube.channels().list(part="contentDetails", mine=True).execute()
    uploads_id = channel["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]

    video_ids = []
    next_page_token = None
    while True:
        playlist = youtube.playlistItems().list(
            part="contentDetails",
            playlistId=uploads_id,
            maxResults=50,
            pageToken=next_page_token
        ).execute()
        video_ids.extend([item["contentDetails"]["videoId"] for item in playlist["items"]])
        next_page_token = playlist.get("nextPageToken")
        if not next_page_token:
            break

    phrases = Counter()
    stopwords = {"the", "a", "in", "to", "and", "of", "for", "on", "at", "is", "with", "by", "from"}

    for i in range(0, len(video_ids), 50):
        batch_ids = video_ids[i:i + 50]
        response = youtube.videos().list(
            part="snippet",
            id=",".join(batch_ids)
        ).execute()
        for item in response["items"]:
            title = clean_text(item["snippet"]["title"])
            desc = clean_text(item["snippet"].get("description", ""))
            combined = f"{title} {desc}"
            words = combined.split()

            # Get single words + 2- and 3-word phrases
            for i in range(len(words)):
                if words[i] not in stopwords:
                    phrases[words[i]] += 1
                if i < len(words) - 1:
                    phrases[f"{words[i]} {words[i+1]}"] += 1
                if i < len(words) - 2:
                    phrases[f"{words[i]} {words[i+1]} {words[i+2]}"] += 1

    most_common = dict(phrases.most_common(100))
    with open("frequent_words.json", "w", encoding="utf-8") as f:
        json.dump(most_common, f, indent=2, ensure_ascii=False)

    print("✅ Extracted common words into frequent_words.json")

if __name__ == "__main__":
    main()
