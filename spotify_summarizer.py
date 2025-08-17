import re
from typing import List, Dict, Any
from dotenv import load_dotenv
import os
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
from bs4 import BeautifulSoup
from IPython.display import Markdown, display, update_display
from spotipy.exceptions import SpotifyException
from openai import OpenAI
import json
import math

# Initialize and constants
#https://developer.spotify.com/dashboard/2fe48f18ec714c7ebdb6254d04fc5c5a is the link to access the Spotify API info

load_dotenv(override=True)
api_key = os.getenv('OPENAI_API_KEY')


if api_key and api_key.startswith('sk-proj-') and len(api_key)>10:
    print("API key looks good so far")
else:
    print("There might be a problem with your API key? Please visit the troubleshooting notebook!")
    
MODEL = 'gpt-4o-mini'
openai = OpenAI()

#Creates the client to connect to Spotify's API based on the credentials stored in the .env file
sp = spotipy.Spotify(auth_manager=SpotifyClientCredentials())

#The URL should be in a format as indicated below
SPOTIFY_URL_RE = re.compile(
    r"https?://open\.spotify\.com/(?P<type>track|album|artist|playlist)/(?P<id>[A-Za-z0-9]+)"
)

item_name = 'George Benson'
link_url = 'https://open.spotify.com/artist/4N8BwYTEC6XqykGvXXlmfv?si=3f7053319ee5437c'

def parse_spotify_id(url: str):
    m = SPOTIFY_URL_RE.match(url.split("?")[0])
    if not m:
        return None, None
    return m.group("type"), m.group("id")


def _track_stub(t):
    return {
        "id": t["id"],
        "name": t["name"],
        "duration_ms": t["duration_ms"],
        "popularity": t.get("popularity"),
        "album": {"id": t["album"]["id"], "name": t["album"]["name"], "release_date": t["album"]["release_date"]},
        "artists": [{"id": a["id"], "name": a["name"]} for a in t["artists"]],
        "preview_url": t.get("preview_url")
    }

def build_track_bundle(track_id: str) -> dict:
    t = sp.track(track_id)
    album = sp.album(t["album"]["id"])
    artist_ids = [a["id"] for a in t["artists"] if a.get("id")]
    artists = [sp.artist(aid) for aid in artist_ids]

    return {
        "kind": "track",
        "id": track_id,
        "url": f"https://open.spotify.com/track/{track_id}",
        "track": {
            "name": t["name"],
            "duration_ms": t["duration_ms"],
            "popularity": t.get("popularity"),
            "preview_url": t.get("preview_url"),
        },
        "album": {
            "id": album["id"],
            "name": album["name"],
            "release_date": album["release_date"],
            "label": album.get("label"),
            "images": album.get("images", [])[:1],
            "total_tracks": album.get("total_tracks"),
        },
        "artists": [{
            "id": a["id"],
            "name": a["name"],
            "genres": a.get("genres", []),
            "followers": (a.get("followers") or {}).get("total"),
            "popularity": a.get("popularity")
        } for a in artists],
    }

def build_album_bundle(album_id: str, sample_tracks: int = 10) -> dict:
    a = sp.album(album_id)
    # pagina todas las pistas
    tracks = []
    results = sp.album_tracks(album_id, limit=50, offset=0)
    tracks.extend(results["items"])
    while results.get("next"):
        results = sp.next(results)
        tracks.extend(results["items"])

    # coge IDs (muestras primeras N para no pasarte de rate)
    ids = [t["id"] for t in tracks if t.get("id")]
    ids_sample = ids[:sample_tracks] if sample_tracks else ids


    # artistas del álbum (suelen venir en la cabecera del álbum)
    artists = [sp.artist(ar["id"]) for ar in a.get("artists", []) if ar.get("id")]

    return {
        "kind": "album",
        "id": album_id,
        "url": f"https://open.spotify.com/album/{album_id}",
        "album": {
            "name": a["name"],
            "release_date": a["release_date"],
            "label": a.get("label"),
            "images": a.get("images", [])[:1],
            "total_tracks": a.get("total_tracks"),
        },
        "artists": [{
            "id": ar["id"],
            "name": ar["name"],
            "genres": ar.get("genres", []),
            "followers": (ar.get("followers") or {}).get("total"),
            "popularity": ar.get("popularity")
        } for ar in artists],
        "tracks_sample": ids_sample,  # IDs incluidas en el muestreo
        "top_tracks_names": [t["name"] for t in tracks[:min(5, len(tracks))]],
    }

def build_playlist_bundle(playlist_id: str, sample_tracks: int = 15) -> dict:
    pl = sp.playlist(playlist_id, fields="id,name,description,followers,owner,external_urls,images")
    # pagina items
    items = []
    results = sp.playlist_items(playlist_id, limit=100)
    items.extend(results["items"])
    while results.get("next"):
        results = sp.next(results)
        items.extend(results["items"])

    tracks = [it.get("track") for it in items if it.get("track") and it["track"].get("id")]
    track_ids = [t["id"] for t in tracks]
    sample_ids = track_ids[:sample_tracks]

    # artistas principales (top 5 por frecuencia en la muestra)
    from collections import Counter
    artist_counts = Counter(a["id"] for t in tracks[:sample_tracks] for a in t.get("artists", []) if a.get("id"))
    top_artist_ids = [aid for aid, _ in artist_counts.most_common(5)]
    top_artists = [sp.artist(aid) for aid in top_artist_ids]

    return {
        "kind": "playlist",
        "id": playlist_id,
        "url": f"https://open.spotify.com/playlist/{playlist_id}",
        "playlist": {
            "name": pl["name"],
            "description": pl.get("description"),
            "images": pl.get("images", [])[:1],
            "followers": (pl.get("followers") or {}).get("total"),
            "owner": (pl.get("owner") or {}).get("display_name"),
            "total_items": len(items),
        },
        "top_artists": [{"id": a["id"], "name": a["name"], "genres": a.get("genres", [])} for a in top_artists],
        "tracks_sample": sample_ids,
        "sample_track_stubs": [_track_stub(t) for t in tracks[:min(5, len(tracks))]],
    }

def build_artist_bundle(artist_id: str, top_tracks_n: int = 10) -> dict:
    ar = sp.artist(artist_id)
    top = sp.artist_top_tracks(artist_id, country="US")["tracks"][:top_tracks_n]
    ids = [t["id"] for t in top if t.get("id")]


    return {
        "kind": "artist",
        "id": artist_id,
        "url": f"https://open.spotify.com/artist/{artist_id}",
        "artist": {
            "name": ar["name"],
            "genres": ar.get("genres", []),
            "followers": (ar.get("followers") or {}).get("total"),
            "popularity": ar.get("popularity"),
            "images": ar.get("images", [])[:1],
        },
        "top_tracks": [_track_stub(t) for t in top],
    }

def fetch_item_bundle(link_or_id: str) -> dict:
    # admite URL completa o ID; decide por tipo
    if link_or_id.startswith("http"):
        typ, _id = parse_spotify_id(link_or_id)
    else:
        # si te pasan solo ID, asume track por defecto (o añade heurística)
        typ, _id = "track", link_or_id

    if not _id:
        raise ValueError("No pude extraer ID de Spotify de esa entrada.")

    if typ == "track":
        return build_track_bundle(_id)
    elif typ == "album":
        return build_album_bundle(_id)
    elif typ == "playlist":
        return build_playlist_bundle(_id)
    elif typ == "artist":
        return build_artist_bundle(_id)
    else:
        raise ValueError(f"Tipo no soportado: {typ}")



def prune_for_prompt(bundle: dict) -> dict:
    b = dict(bundle)
    # quita imágenes grandes
    for key in ("album","artist","playlist"):
        if key in b and isinstance(b[key], dict):
            if "images" in b[key]:
                b[key]["images"] = b[key]["images"][:1]
    # reduce stubs
    if b.get("top_tracks"):
        for t in b["top_tracks"]:
            t.pop("preview_url", None)
    if b.get("sample_track_stubs"):
        for t in b["sample_track_stubs"]:
            t.pop("preview_url", None)
    return b

system_prompt = (
    "You are an assistant that analyzes Spotify items (track/album/playlist/artist) and writes a short, useful markdown summary for listeners. "
    "If kind=track: highlight song title, album (year), key artist facts (genres/followers), and sound vibe from audio features.\n"
    "If kind=album: name, year/label, main artist(s), notable tracks, and overall vibe from aggregated features.\n"
    "If kind=playlist: name/owner/followers, dominant artists/genres, and mood from aggregated features; cite 3–5 sample tracks.\n"
    "If kind=artist: name, followers/popularity, genres, top tracks (2–3), overall vibe from features, and 3–5 similar artists.\n"
    "Respond in markdown."
)

def get_summary_user_prompt(item_name: str, link: str) -> str:
    bundle = fetch_item_bundle(link)
    bundle = prune_for_prompt(bundle)
    return (
        f"You are looking at an Item called: {item_name}\n"
        "Here is the JSON with Spotify-derived details. Use it to craft the summary.\n"
        "```json\n"
        f"{json.dumps(bundle, ensure_ascii=False)}\n"
        "```\n"
    )[:5000]

def create_summary_stream(item_name, url):
    stream = openai.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": get_summary_user_prompt(item_name, url)}
          ],
        stream=True
    )
    response = ""
    display_handle = display(Markdown(""), display_id=True)
    for chunk in stream:
        response += chunk.choices[0].delta.content or ''
        response = response.replace("```","").replace("markdown", "")
        update_display(Markdown(response), display_id=display_handle.display_id)

create_summary_stream(item_name, link_url)
