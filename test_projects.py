import asyncio
import tempfile
from pathlib import Path

import database


async def main():

    # Use a temporary database, not your actual bridge.db.
    with tempfile.TemporaryDirectory() as temp_dir:

        database.DB_PATH = Path(temp_dir) / "test.db"

        try:
            await database.initialize()

            project = await database.create_project_draft(
                guild_id="test_guild",
                creator_id="test_user",
                title="Bridge Bot",
                description="A Discord community management bot.",
                project_type="recruiting",
                objectives="Build project management functionality."
            )

            print("\nCreated project:")
            print(project)

            project_id = project["project_id"]

            # Test editing.
            updated = await database.update_project_draft(
                project_id,
                "test_guild",
                "test_user",
                objectives="Build project management and contributor tracking."
            )

            print("\nUpdated project:")
            print(updated)

            # Test retrieval.
            retrieved = await database.get_project(
                project_id,
                "test_guild"
            )

            print("\nRetrieved project:")
            print(retrieved)

            # Test creator lookup.
            projects = await database.list_creator_projects(
                "test_guild",
                "test_user"
            )

            print("\nCreator's projects:")
            print(projects)

            print("\nAll tests completed!")

        finally:
            await database.close()


asyncio.run(main())
