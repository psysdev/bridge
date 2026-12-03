
import asyncio
import tempfile
from pathlib import Path

import database


async def main():

    with tempfile.TemporaryDirectory() as temp_dir:

        database.DB_PATH = Path(temp_dir) / "test.db"

        try:
            await database.initialize()

            # Create a test draft.
            project = await database.create_project_draft(
                guild_id="test_guild",
                creator_id="creator_1",
                title="Test Project",
                description="Testing the follower system.",
                project_type="recruiting"
            )

            project_id = project["project_id"]

            # Simulate the publication process.
            reserved = await database.begin_project_publish(
                project_id,
                "test_guild",
                "creator_1"
            )

            assert reserved is True

            saved = await database.finish_project_publish(
                project_id,
                "test_guild",
                "creator_1",
                forum_id="test_forum",
                thread_id="test_thread"
            )

            assert saved is True

            print("Test project published.")

            # Test following.
            first = await database.follow_project(
                project_id,
                "test_guild",
                "member_1"
            )

            print("First follow:", first["result"])
            assert first["result"] == "FOLLOWED"

            # Test duplicate following.
            duplicate = await database.follow_project(
                project_id,
                "test_guild",
                "member_1"
            )

            print("Duplicate follow:", duplicate["result"])
            assert duplicate["result"] == "ALREADY_FOLLOWING"

            # Test another follower.
            second = await database.follow_project(
                project_id,
                "test_guild",
                "member_2"
            )

            assert second["result"] == "FOLLOWED"

            # Test follower listing.
            followers = await database.list_followed_projects(
                "test_guild",
                "member_1"
            )

            print("Member 1 follows:", len(followers))
            assert len(followers) == 1

            # Test follower count.
            count = await database.count_project_followers(
                project_id,
                "test_guild"
            )

            print("Project follower count:", count)
            assert count == 2

            # Test unfollowing.
            removed = await database.unfollow_project(
                project_id,
                "test_guild",
                "member_1"
            )

            print("Unfollow:", removed["result"])
            assert removed["result"] == "UNFOLLOWED"

            # Test follower count again.
            count = await database.count_project_followers(
                project_id,
                "test_guild"
            )

            print("Follower count after unfollow:", count)
            assert count == 1

            print("\nAll follower tests passed!")

        finally:
            await database.close()


asyncio.run(main())
