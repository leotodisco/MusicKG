from neo4j import GraphDatabase
from dotenv import load_dotenv
from settings import settings
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
import logging
import csv
import ast
from agent import search_wikipedia, extract_relations
import json

load_dotenv()

KG_URI = settings.NEO4J_URI
KG_AUTH = (settings.NEO4J_USER, settings.NEO4J_PASSWORD)

# Initialize Spotify Client
spotify = spotipy.Spotify(client_credentials_manager=SpotifyClientCredentials(
    client_id=settings.SPOTIFY_CLIENT_ID,
    client_secret=settings.SPOTIFY_CLIENT_SECRET
))

with GraphDatabase.driver(KG_URI, auth=KG_AUTH) as driver:
    driver.verify_connectivity()

# A. Fonti Strutturate (API)
# Spotify API: Here I will find artist names, genres, and images and collaborators.

def retrieve_spotify_artists_data(query="genre:pop", limit=10):
    """
    Search for artists on Spotify.
    
    Args:
        query (str): The search query (e.g., 'genre:pop', 'artist:The Beatles').
        limit (int): Number of artists to retrieve (max 50).
        
    Returns:
        list: A list of dictionaries containing artist details.
    """
    logging.info(f"Searching for artists with query: '{query}'...")
    results = spotify.search(q=query, type='artist', limit=limit)
    artists = results['artists']['items']
    
    processed_artists = []
    
    for artist in artists:
        data = {
            'spotify_id': artist['id'],
            'name': artist['name'],
            'genres': artist['genres'],
            'popularity': artist['popularity'],
            'followers': artist['followers']['total'],
            'image_url': artist['images'][0]['url'] if artist['images'] else None,
            'spotify_url': artist['external_urls']['spotify']
        }
        processed_artists.append(data)
        
    return processed_artists

def populate_knowledge_graph(artists):
    with GraphDatabase.driver(KG_URI, auth=KG_AUTH) as driver:
        logging.info(f"Populating knowledge graph... {len(artists)} artists")
        
        # Open the session ONCE outside the loop
        with driver.session() as session:
            for artist in artists:
                session.run(
                    """
                    MERGE (a:Artist {name: $name})
                    ON CREATE SET
                        a.genres = $genres,
                        a.image_url = $image_url
                    ON MATCH SET
                        a.genres = $genres,
                        a.image_url = $image_url
                    """,
                    name=artist['artist_name'],
                    genres=artist['artist_genre'],
                    image_url=artist['artist_img']
                )

def populate_inspired_relations(main_artist_name, inspired_by_list):
    with GraphDatabase.driver(KG_URI, auth=KG_AUTH) as driver:
        # Open the session ONCE outside the loop
        with driver.session() as session:
            for inspired_artist in inspired_by_list:
                session.run(
                    """
                    MERGE (a:Artist {name: $main_artist})
                    MERGE (b:Artist {name: $inspired_artist})
                    MERGE (a)-[:INSPIRED_BY]->(b)
                    """,
                    main_artist=main_artist_name,
                    inspired_artist=inspired_artist
                )

def populate_collaborated_relations(main_artist_name, collaborated_with_list):
    with GraphDatabase.driver(KG_URI, auth=KG_AUTH) as driver:
        # Open the session ONCE outside the loop
        with driver.session() as session:
            for collaborator in collaborated_with_list:
                session.run(
                    """
                    MERGE (a:Artist {name: $main_artist})
                    MERGE (b:Artist {name: $collaborator})
                    MERGE (a)-[:COLLABORATED_WITH]->(b)
                    """,
                    main_artist=main_artist_name,
                    collaborator=collaborator
                )

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    artists = []
    
    with open("artists.csv", "r") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            if i >= 20:
                break
            artists.append(row)

    for artist in artists:
        logging.info(f"Found: {artist['artist_name']}")

    populate_knowledge_graph(artists)

    for artist in artists:
        try:
            content = search_wikipedia(f"""{artist['artist_name']}""")
            if content:
                relations = extract_relations(artist['artist_name'], content)
                if relations:
                    try:
                        relations_dict = json.loads(relations)
                    except Exception as e:
                        logging.error(f"""Errore {str(e)} per la stringa: {relations}. """)
                        relations_dict = {}
                    logging.info(f"extracted: {relations_dict}")
                    
                    inspired_by = relations_dict.get('inspired_by', [])
                    populate_inspired_relations(artist['artist_name'], inspired_by)

                    collaborated_with = relations_dict.get('collaborated_with', [])
                    populate_collaborated_relations(artist['artist_name'], collaborated_with)

        except Exception as e:
            logging.error(f"Error processing {artist['artist_name']}: {e}")


def get_inspired_by(artist_name: str):
    with GraphDatabase.driver(KG_URI, auth=KG_AUTH) as driver:
        with driver.session() as session:
            # Recursive query for paths up to depth 2, case-insensitive
            result = session.run("""
                MATCH p = (a:Artist)-[:INSPIRED_BY*1..2]->(b:Artist)
                WHERE toLower(a.name) = toLower($artist_name)
                RETURN [node IN nodes(p) | node.name] AS path_names
            """, artist_name=artist_name)
            
            # Format: [['Start', 'Next'], ['Start', 'Next', 'End'], ...]
            return [record["path_names"] for record in result]

def get_collaborated_with(artist_name: str):
    with GraphDatabase.driver(KG_URI, auth=KG_AUTH) as driver:
        with driver.session() as session:
            result = session.run("""        
            MATCH (a:Artist {name: $artist_name})-[:COLLABORATED_WITH]->(b:Artist)
            RETURN b.name AS collaborated_with
            """, artist_name=artist_name)
            return [record["collaborated_with"] for record in result]