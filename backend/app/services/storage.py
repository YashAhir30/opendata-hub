import os
import shutil
from typing import Optional
from app.database.session import settings

# Initialize Supabase client if keys are present
supabase_client = None
if settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY:
    try:
        from supabase import create_client
        supabase_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_KEY)
    except Exception as e:
        print(f"Failed to initialize Supabase client: {e}. Falling back to local storage.")

# Local storage configuration
LOCAL_STORAGE_DIR = os.path.join(os.getcwd(), ".storage")
BUCKET_NAME = "opendata-hub"

class StorageService:
    @staticmethod
    def _ensure_local_dir(path: str):
        full_dir = os.path.dirname(os.path.join(LOCAL_STORAGE_DIR, path))
        os.makedirs(full_dir, exist_ok=True)

    @classmethod
    def upload_file(cls, file_content: bytes, destination_path: str) -> str:
        """
        Uploads file to Supabase Storage if configured; otherwise, saves locally.
        Returns the path identifier.
        """
        cleaned_path = destination_path.lstrip('/')

        if supabase_client:
            try:
                # Ensure bucket exists
                # Supabase storage library doesn't always have a clean create_bucket, but we assume it exists
                # or upload will fail and catch exception for local fallback
                supabase_client.storage.from_(BUCKET_NAME).upload(
                    path=cleaned_path,
                    file=file_content,
                    file_options={"x-upsert": "true"}
                )
                return f"supabase://{cleaned_path}"
            except Exception as e:
                print(f"Supabase upload failed: {e}. Falling back to local storage.")

        # Local Fallback
        local_path = os.path.join(LOCAL_STORAGE_DIR, cleaned_path)
        cls._ensure_local_dir(cleaned_path)
        with open(local_path, "wb") as f:
            f.write(file_content)
        return f"local://{cleaned_path}"

    @classmethod
    def download_file(cls, stored_path: str) -> bytes:
        """
        Downloads a file from Supabase or reads it from the local disk.
        """
        if stored_path.startswith("supabase://"):
            cleaned_path = stored_path.replace("supabase://", "")
            if supabase_client:
                try:
                    res = supabase_client.storage.from_(BUCKET_NAME).download(cleaned_path)
                    return res
                except Exception as e:
                    print(f"Supabase download failed: {e}. Attempting local read.")
            # If supabase client failed, try local fallback as backup
            local_path = os.path.join(LOCAL_STORAGE_DIR, cleaned_path)
            if os.path.exists(local_path):
                with open(local_path, "rb") as f:
                    return f.read()
            raise FileNotFoundError("File not found on Supabase and local backup is missing.")

        elif stored_path.startswith("local://"):
            cleaned_path = stored_path.replace("local://", "")
            local_path = os.path.join(LOCAL_STORAGE_DIR, cleaned_path)
            with open(local_path, "rb") as f:
                return f.read()
        else:
            # Assume it's a relative local path directly
            local_path = os.path.join(LOCAL_STORAGE_DIR, stored_path)
            if os.path.exists(local_path):
                with open(local_path, "rb") as f:
                    return f.read()
            raise FileNotFoundError(f"File not found: {stored_path}")

    @classmethod
    def delete_file(cls, stored_path: str) -> bool:
        """
        Deletes a file from Supabase or local storage.
        """
        try:
            if stored_path.startswith("supabase://"):
                cleaned_path = stored_path.replace("supabase://", "")
                if supabase_client:
                    supabase_client.storage.from_(BUCKET_NAME).remove([cleaned_path])
                    return True
            elif stored_path.startswith("local://"):
                cleaned_path = stored_path.replace("local://", "")
                local_path = os.path.join(LOCAL_STORAGE_DIR, cleaned_path)
                if os.path.exists(local_path):
                    os.remove(local_path)
                    return True
            return False
        except Exception as e:
            print(f"Failed to delete file: {e}")
            return False

    @classmethod
    def get_download_url(cls, stored_path: str) -> str:
        """
        Returns a download URL. For local files, returns a relative API path.
        For Supabase, returns a signed URL or public URL.
        """
        if stored_path.startswith("supabase://"):
            cleaned_path = stored_path.replace("supabase://", "")
            if supabase_client:
                try:
                    # Generate a signed URL valid for 1 hour
                    res = supabase_client.storage.from_(BUCKET_NAME).create_signed_url(cleaned_path, 3600)
                    return res.get("signedURL", f"/api/uploads/download?path={stored_path}")
                except Exception:
                    pass
            return f"/api/uploads/download?path={stored_path}"
        else:
            return f"/api/uploads/download?path={stored_path}"
