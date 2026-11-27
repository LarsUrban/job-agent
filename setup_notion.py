import os
from pathlib import Path

from notion_store import create_database
from notion_views import set_properties, set_up_views

ENV_FILE = Path(".env")


def append_to_env(name, value):
    with ENV_FILE.open("a") as env_file:
        env_file.write(f"{name}={value}\n")
    os.environ[name] = value


def main():
    if os.environ.get("NOTION_DATA_SOURCE_ID"):
        print("Notion database already set up, only refreshing views and colors.")
    else:
        data_source_id, database_url = create_database()
        append_to_env("NOTION_DATA_SOURCE_ID", data_source_id)
        append_to_env("NOTION_DATABASE_URL", database_url)
        print(f"Created Notion database {database_url}")
    set_properties()
    set_up_views()


if __name__ == "__main__":
    main()
