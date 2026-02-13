#!/usr/bin/env python3
"""Upload a video to YouTube using the YouTube Data API v3.

Usage:
    python youtube_upload.py <video_file> --title "Title" [--description "Desc"] [--tags "tag1,tag2"]

First run will open a browser for OAuth consent. Token is cached for future runs.
"""

import argparse
import os
import sys
import json
from pathlib import Path

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CONFIG_DIR = Path(__file__).parent.parent / "config"
CLIENT_SECRET_FILE = CONFIG_DIR / "client_secret.json"
TOKEN_FILE = CONFIG_DIR / "youtube_token.json"

CHANNEL_ID = "UCA35kotsFT1brdKfHu6y32w"  # @gvtaipodcast


def get_authenticated_service():
    """Get an authenticated YouTube API service."""
    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRET_FILE.exists():
                print(f"ERROR: {CLIENT_SECRET_FILE} not found!")
                print("Download OAuth credentials from Google Cloud Console.")
                sys.exit(1)

            flow = InstalledAppFlow.from_client_secrets_file(
                str(CLIENT_SECRET_FILE), SCOPES
            )
            creds = flow.run_local_server(port=8099, open_browser=True)

        # Save token for future runs
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
        print(f"Token saved to {TOKEN_FILE}")

    return build("youtube", "v3", credentials=creds)


def upload_video(
    youtube,
    video_file: str,
    title: str,
    description: str = "",
    tags: list = None,
    category_id: str = "28",  # 28 = Science & Technology
    privacy: str = "public",
    thumbnail: str = None,
):
    """Upload a video to YouTube."""
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags or [],
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(
        video_file,
        mimetype="video/mp4",
        resumable=True,
        chunksize=10 * 1024 * 1024,  # 10MB chunks
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    print(f"Uploading {video_file}...")
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"  Upload {int(status.progress() * 100)}% complete")

    video_id = response["id"]
    video_url = f"https://youtu.be/{video_id}"
    print(f"\n✅ Upload complete!")
    print(f"   Video ID: {video_id}")
    print(f"   URL: {video_url}")

    # Set thumbnail if provided
    if thumbnail and os.path.exists(thumbnail):
        print(f"Setting thumbnail: {thumbnail}")
        youtube.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(thumbnail, mimetype="image/png"),
        ).execute()
        print("✅ Thumbnail set!")

    return video_id, video_url


def main():
    parser = argparse.ArgumentParser(description="Upload video to YouTube")
    parser.add_argument("video_file", help="Path to video file (mp4)")
    parser.add_argument("--title", required=True, help="Video title")
    parser.add_argument("--description", default="", help="Video description")
    parser.add_argument("--tags", default="", help="Comma-separated tags")
    parser.add_argument(
        "--category", default="28", help="Category ID (28=Science & Tech)"
    )
    parser.add_argument(
        "--privacy", default="public", choices=["public", "private", "unlisted"]
    )
    parser.add_argument("--thumbnail", help="Path to thumbnail image")
    parser.add_argument(
        "--auth-only", action="store_true", help="Just authenticate, don't upload"
    )

    args = parser.parse_args()

    youtube = get_authenticated_service()

    if args.auth_only:
        print("✅ Authentication successful! Token cached.")
        return

    if not os.path.exists(args.video_file):
        print(f"ERROR: Video file not found: {args.video_file}")
        sys.exit(1)

    tags = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else []
    tags = tags or ["AI", "artificial intelligence", "tech news", "AI podcast"]

    video_id, video_url = upload_video(
        youtube,
        args.video_file,
        title=args.title,
        description=args.description,
        tags=tags,
        category_id=args.category,
        privacy=args.privacy,
        thumbnail=args.thumbnail,
    )

    # Output JSON for pipeline integration
    result = {"video_id": video_id, "url": video_url, "title": args.title}
    print(f"\nJSON: {json.dumps(result)}")


if __name__ == "__main__":
    main()
