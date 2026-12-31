import os
import sys
import argparse
import urllib.parse
import getpass
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from pymongo import MongoClient

COLLECTION_DATE_FIELDS = {
    "automation_logs": "timestamp",
    "automation_runs": "started_at",
    "backlinks": "started_at",
}

def cleanup_atlas_logs(days, skip_prompt=False, collections=None):
    if collections is None:
        collections = list(COLLECTION_DATE_FIELDS.keys())

    invalid = [c for c in collections if c not in COLLECTION_DATE_FIELDS]
    if invalid:
        print(f"Error: Unknown collection(s): {', '.join(invalid)}. Valid options: {', '.join(COLLECTION_DATE_FIELDS.keys())}")
        return False

    if not collections:
        print("Error: No collections specified for cleanup.")
        return False

    # Load environment variables from .env in the same directory
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    load_dotenv(dotenv_path=env_path)
    
    # Get the Atlas URI
    atlas_uri = os.getenv("MONGO_URI_ATLAS")
    if not atlas_uri:
        print("Error: MONGO_URI_ATLAS not found in environment or .env file.")
        return False
        
    if not skip_prompt:
        # Extract the password from the URI to use it as an authorization check
        try:
            parsed_uri = urllib.parse.urlparse(atlas_uri)
            expected_password = parsed_uri.password
        except Exception:
            expected_password = None
            
        if not expected_password:
            print("Error: Could not extract password from the MongoDB URI.")
            return False
            
        # Prompt the user for the Atlas password for safety
        print("WARNING: You are about to delete old logs from the database.")
        entered_password = getpass.getpass("Please enter the MongoDB Atlas password to confirm: ")
        
        # URL-decode the expected password just in case it contains special characters
        decoded_expected_password = urllib.parse.unquote(expected_password)
        
        if entered_password != expected_password and entered_password != decoded_expected_password:
            print("Error: Incorrect password. Aborting operation.")
            return False
            
        print(f"\nPassword verified. Connecting to MongoDB Atlas...")
    else:
        print("Non-interactive mode enabled. Connecting to MongoDB Atlas...")
    try:
        client = MongoClient(atlas_uri)
        # Try to ping to verify connection
        client.admin.command('ping')
        
        # Determine database name (same logic as database.py)
        db_name = os.getenv("MONGO_DB_NAME", "").strip() or None
        if not db_name:
            try:
                db_name = client.get_default_database().name
            except:
                pass
        if not db_name:
            try:
                path = atlas_uri.split("?", 1)[0].rsplit("/", 1)[-1]
                if path and not path.startswith("mongodb"):
                    db_name = path
            except:
                pass
        if not db_name:
            db_name = os.getenv("MONGO_DB_FALLBACK", "seo_bot_db")
            
        print(f"Using database: {db_name}")
        db = client[db_name]
        
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
        print(f"Deleting documents older than {cutoff_date.isoformat()} ({days} days) from: {', '.join(collections)}...")
        
        for coll_name in collections:
            date_field = COLLECTION_DATE_FIELDS[coll_name]
            result = db[coll_name].delete_many({date_field: {"$lt": cutoff_date}})
            print(f"Deleted {result.deleted_count} documents from '{coll_name}'.")
        
        print("\nCleanup completed successfully.")
        return True
        
    except Exception as e:
        print(f"Failed to connect or delete logs: {e}")
        return False
    finally:
        if 'client' in locals():
            client.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Delete old logs from MongoDB Atlas.")
    parser.add_argument(
        "--days",
        type=int,
        default=10,
        help="Delete documents older than this many days (default: 10).",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip interactive password confirmation prompt (for CI/automated runs).",
    )
    parser.add_argument(
        "--collections",
        type=str,
        default=",".join(COLLECTION_DATE_FIELDS.keys()),
        help=(
            "Comma-separated collections to clean "
            f"(default: {','.join(COLLECTION_DATE_FIELDS.keys())})."
        ),
    )
    args = parser.parse_args()
    selected_collections = [c.strip() for c in args.collections.split(",") if c.strip()]
    success = cleanup_atlas_logs(args.days, skip_prompt=args.yes, collections=selected_collections)
    if not success:
        sys.exit(1)
