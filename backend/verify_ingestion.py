import httpx
import time
import sys

def main():
    base_url = "http://localhost:8000"

    # 1. Login to get JWT Token
    print("Logging in to obtain auth token...")
    try:
        login_res = httpx.post(f"{base_url}/api/auth/login", data={
            "username": "admin@opendatahub.ai",
            "password": "admin123"
        })
        login_res.raise_for_status()
        token = login_res.json()["access_token"]
        print("Successfully obtained authorization token.")
    except Exception as e:
        print(f"Error during login: {e}")
        sys.exit(1)

    # 2. Trigger World Bank Ingestion
    print("\nTriggering World Bank population data ingestion...")
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "source_id": 1,
        "dataset_name": "World Bank - Total Population",
        "options": {
            "indicator": "SP.POP.TOTL"
        }
    }

    try:
        trigger_res = httpx.post(f"{base_url}/api/ingestion/trigger", json=payload, headers=headers)
        trigger_res.raise_for_status()
        print("Ingestion job triggered successfully.")
        print(trigger_res.json()["message"])
    except Exception as e:
        print(f"Error triggering ingestion: {e}")
        sys.exit(1)

    # 3. Poll database/job status until complete
    print("\nPolling job status (waiting for background task to complete)...")
    for i in range(15):
        time.sleep(2)
        try:
            status_res = httpx.get(f"{base_url}/api/datasets", headers=headers)
            status_res.raise_for_status()
            datasets = status_res.json()
            if datasets:
                dataset = datasets[0]
                status = dataset.get("status")
                print(f"Polling check {i+1}: Dataset status is {status}")
                if status == "ACTIVE":
                    print("\n🎉 INGESTION SUCCESSFUL!")
                    print(f"Dataset ID: {dataset.get('id')}")
                    print(f"Name: {dataset.get('name')}")
                    print(f"Rows: {dataset.get('row_count')}, Columns: {dataset.get('column_count')}")
                    return
                elif status == "FAILED":
                    print("\n❌ Ingestion job failed!")
                    return
            else:
                print(f"Polling check {i+1}: No datasets created yet.")
        except Exception as e:
            print(f"Error checking status: {e}")

    print("\nTimeout: Ingestion job is still running in background.")

if __name__ == "__main__":
    main()
