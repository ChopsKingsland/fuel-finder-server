from updater.oauth import OAuthManager
from updater.fuel_api import FuelFinderAPI
from updater.database import Database
from updater.sync_manager import SyncManager


def force_price_sync():
    print("Starting forced full price sync...")
    oauth = OAuthManager()
    api = FuelFinderAPI(oauth)
    db = Database()
    sync = SyncManager(api, db)

    try:
        if not db.acquire_lock("price_update"):
            print("Price update is currently running in the background. Please try again later.")
            return

        try:
            # Force the full price sync
            sync.full_price_sync()
            print("Forced full price sync complete!")
        except Exception as e:
            db.rollback()
            print(f"Forced price sync failed: {e}")
        finally:
            try:
                db.release_lock("price_update")
            except Exception as e:
                db.rollback()
                print(f"Failed to release lock: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    force_price_sync()
