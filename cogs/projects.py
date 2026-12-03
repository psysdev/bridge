import traceback
import discord
from discord import app_commands
from discord.ext import commands
import database
from config import guild_id , pfc_id

class ProjectCreateModal(discord.ui.Modal, title="Create Project Draft"):

        project_title = discord.ui.TextInput(
            label="Project Title",
            placeholder="Enter your project name..",
            max_length=100
        )
        project_description = discord.ui.TextInput(
            label="Project Description",
            placeholder="Describe your project..",
            style=discord.TextStyle.long,
            max_length=4000
        )
        project_objectives=discord.ui.TextInput(
            label="Objectives {optional}",
            placeholder="What do you intend to achieve?",
            style=discord.TextStyle.long,
            required=False,
            max_length=1000
        )

        def __init__(self,project_type):
            super().__init__()
            self.project_type=project_type

        async def on_submit(self,interaction:discord.Interaction):
            if interaction.guild_id is None:
                await interaction.response.send_message(
                    "Projects must be created inside a server.",
                    ephemeral=True
                )
                return
            try:
                project=await database.create_project_draft(
                    guild_id=interaction.guild_id,
                    creator_id=interaction.user.id,
                    title=self.project_title.value,
                    description=self.project_description.value,
                    objectives=self.project_objectives.value or None,
                    project_type=self.project_type
                )
            except (ValueError,TypeError) as error:
                await interaction.response.send_message(
                    f"Could not create project: {error}",
                    ephemeral=True
                )
                return
            except Exception:
                traceback.print_exc()
                await interaction.response.send_message(
                    "Something went wrong while saving your project.",
                    ephemeral=True
                )
                return
            
            embed = discord.Embed(
                title="Project Draft Created!",
                description=project["title"],
                color=discord.Color.blurple()
            )

            embed.add_field(
                name="Project ID",
                value=str(project["project_id"]),
                inline=True
            )

            embed.add_field(
                name="Type",
                value=project["project_type"].title(),
                inline=True
            )

            embed.add_field(
                name="Status",
                value=project["status"],
                inline=True
            )

            embed.set_footer(
                text="Your draft is saved but has not been published."
            )

            await interaction.response.send_message(
                embed=embed,
                ephemeral=True
            )

class ProjectEditModal(discord.ui.Modal, title="Edit Project Draft"):
    def __init__(self,project):
        super().__init__()

        self.project_id = project["project_id"]
        self.guild_id = project["guild_id"]
        self.creator_id = project["creator_id"]

        self.title_input= discord.ui.TextInput(
            label = "Project title",
            default = project["title"],
            max_length = 100
        )
        self.description_input = discord.ui.TextInput(
            label="Project Description",
            default=project["description"] or "",
            placeholder="What do you intend to achieve?",
            style=discord.TextStyle.long,
            required=False,
            max_length=1000
        )

        self.objectives_input = discord.ui.TextInput(
        label="Project Objectives",
        default=project["objectives"] or "",
        placeholder="What do you intend to achieve?",
        style=discord.TextStyle.long,
        required=False,
        max_length=1000
        )

        self.add_item(self.title_input)
        self.add_item(self.description_input)
        self.add_item(self.objectives_input)

    async def on_submit(self,interaction:discord.Interaction):
        if (
            interaction.guild_id is None
            or str(interaction.guild_id) != str(self.guild_id)
            or str(interaction.user.id) != str(self.creator_id)
        ):
            await interaction.response.send_message(
                "You are not authorized to edit this project.",
                ephemeral=True
            )
            return
        try:
            updated = await database.update_project_draft(
                project_id=self.project_id,
                guild_id=self.guild_id,
                creator_id=self.creator_id,
                title=self.title_input.value,
                description=self.description_input.value,
                objectives=self.objectives_input.value or None,
            )
            
            if updated is None:
                await interaction.response.send_message(
                    "Project not found or you do not own this draft.",
                )
                return
        except (ValueError, TypeError) as error:
            await interaction.response.send_message(
                f"Could not update project: {error}",
                ephemeral=True
            )
            return
        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "An unexpected error occurred while updating the project.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Project Draft Updated",
            description=updated["title"],
            color=discord.Color.green()
        )

        embed.add_field(
            name="Status",
            value=updated["status"],
            inline=True
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

def build_project_embed(project):
    
    embed = discord.Embed(
        title=project["title"],
        description=project["description"],
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="Project Type",
        value=project["project_type"].title(),
        inline=True
    )

    if project["project_type"] =="recruiting":
        recruitment_status = (
            "Open to contributors"
            if project["recruitment_open"]
            else "Closed to contributors"
        )

        embed.add_field(
            name="Recruitment",
            value=recruitment_status,
            inline=True
        )

    if project["objectives"]:
        embed.add_field(
            name="Objectives",
            value=project["objectives"],
            inline=False
        )

    embed.add_field(
        name="Project Lead",
        value=f"<@{project['creator_id']}>",
        inline=True
    )

    embed.set_footer(
        text=f"Bridge Projects | Project #{project['project_id']}"
    )

    return embed

class PublishConfirmView(discord.ui.View):
    def __init__(self,bot,project_id,guild_id,creator_id):
        super().__init__(timeout=120)
        self.bot = bot
        self.project_id=project_id
        self.guild_id = str(guild_id)
        self.creator_id = str(creator_id)

    @discord.ui.button(
        label="Confirm publication",
        style=discord.ButtonStyle.success
    )
    async def confirm(
        self,
        interaction:discord.Interaction,
        button:discord.ui.Button
    ):
        if (
            str(interaction.user.id) != self.creator_id
            or str(interaction.guild_id) != self.guild_id
        ):
            await interaction.response.send_message(
                "You are not authorized to publish this project.",
                ephemeral=True
            )
            return
        await interaction.response.defer(
            ephemeral=True,
            thinking=True
        )
        reserved = False
        thread = None

        try:
            project = await database.get_project(
                self.project_id,
                self.guild_id
            )
            if project is None:
                await interaction.followup.send(
                    "Project not found.",
                    ephemeral=True
                )
                return
            if str(project["creator_id"]) != self.creator_id:
                await interaction.followup.send(
                    "You do not own this project.",
                    ephemeral=True
                )
                return
            if project["status"] != 'DRAFT':
                await interaction.followup.send(
                    "This project is no longer a draft.",
                    ephemeral=True
                )
                return
            if project["publication_state"] != "NOT_PUBLISHED":
                await interaction.followup.send(
                    "This project is already being published, "
                    "published, or requires publication review.",
                    ephemeral=True
                )
                return
            forum = self.bot.get_channel(pfc_id)
            if forum is None:
                forum = await self.bot.fetch_channel(
                    pfc_id
                )
            if not isinstance(forum,discord.ForumChannel):
                raise RuntimeError(
                    "Configured Projects channel is not a forum!"
                )
            if str(forum.guild.id) != self.guild_id:
                raise RuntimeError(
                    "Projects forum belongs to another server!"
                )
            
            bot_member = interaction.guild.me

            if bot_member is None:
                bot_member = await interaction.guild.fetch_member(
                    self.bot.user.id
                )
            permissions = forum.permissions_for(bot_member)

            if not permissions.view_channel:
                raise RuntimeError(
                    "Bot is missing View Channel permission."
                )
            
            if not permissions.send_messages:
                raise RuntimeError(
                    "Bot is missing Send Messages permission."
                )
            
            if not permissions.embed_links:
                raise RuntimeError(
                    "Bot is missing Embed Links permission."
                )
            
            reserved = await database.begin_project_publish(
                project_id=self.project_id,
                guild_id=self.guild_id,
                creator_id=self.creator_id
            )

            if not reserved:
                await interaction.followup.send(
                    "Publication could not be started. "
                    "The project may already be processing.",
                    ephemeral=True
                )
                return
            
            thread, starter_message = await forum.create_thread(
                name=project["title"],
                embed=build_project_embed(project),
                allowed_mentions=discord.AllowedMentions.none(),
                reason=f"Published Bridge project #{self.project_id}"
            )

            saved = await database.finish_project_publish(
                project_id=self.project_id,
                guild_id=self.guild_id,
                creator_id=self.creator_id,
                forum_id=forum.id,
                thread_id=thread.id
            )

            if not saved:
                await database.mark_project_publish_review(
                    self.project_id
                )

                await interaction.followup.send(
                    "The discord post was created, but its database "
                    "record could not be finalized.\n\n"
                    f"Post: {thread.jump_url}\n"
                    "Publication has been flagged for review. "
                    "Do not publish this draft again.",
                    ephemeral=True
                )
                self.stop()
                return
            await interaction.followup.send(
                f"**Project published successfully!**\n\n"
                f"{thread.jump_url}",
                ephemeral=True
            )
            print(
                f"Project #{self.project_id} published: {thread.id}"
            )
            self.stop()
        except (discord.Forbidden, discord.NotFound) as error:
            if reserved:
                await database.release_project_publish(
                    self.project_id
                )
            print(f"Project publication rejected: {error}")

            await interaction.followup.send(
                "Discord rejected publication. "
                "Check the forum channel and boto permissions, "
                "then try again.",
                ephemeral=True
            )
        except discord.HTTPException as error:
            print(f"Discord HTTP error: {error}")
            if reserved:
                if 400 <= error.status < 500 and error.status != 429:
                    await database.release_project_publish(
                        self.project_id
                    )
                else:
                    await database.mark_project_publish_review(
                        self.project_id
                    )
            await interaction.followup.send(
                "Discord returned an API error. "
                "The publication state has been handled conservatively. "
                "Check the project record before retrying.",
                ephemeral=True
            )
        except Exception as error:
            traceback.print_exc()
            if reserved:
                await database.mark_project_publish_review(
                    self.project_id
                )
            message=(
                "An unexpected error occurred during publication. "
                "Please inspect the project before attempting again."
            )
            if thread is not None:
                message += f"\n\nCreated forum post: {thread.jump_url}"
            await interaction.followup.send(
                message,
                ephemeral=True
            )
        
    @discord.ui.button(
        label="Cancel",
        style=discord.ButtonStyle.secondary
    )
    async def cancel(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        if (
            str(interaction.user.id) != self.creator_id
            or str(interaction.guild_id) != self.guild_id
        ):

            await interaction.response.send_message(
                "You cannot cancel another member's publication.",
                ephemeral=True
            )
            return

        await interaction.response.edit_message(
            content="Publication cancelled. Your draft remains saved.",
            embed=None,
            view=None
        )

        self.stop()


class ProjectCog(
    commands.GroupCog,
    group_name="project",
    group_description="Create and manage community projects"
):
    def __init__(self,bot):
        self.bot = bot

    @app_commands.command(
        name="following",
        description="View projects you're following."
    )
    async def following(
        self,
        interaction: discord.Interaction
    ):

        if interaction.guild_id is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return

        try:
            projects = await database.list_followed_projects(
                guild_id=interaction.guild_id,
                user_id=interaction.user.id,
                limit=10
            )

        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "Could not retrieve your followed projects.",
                ephemeral=True
            )
            return

        if not projects:
            await interaction.response.send_message(
                "You're not following any projects yet.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Projects You're Following",
            color=discord.Color.blurple()
        )

        for project in projects:

            value = (
                f"**Status:** {project['status']}\n"
                f"**Type:** {project['project_type'].title()}"
            )

            if project["discord_thread_id"]:

                value += (
                    f"\n[Open project](https://discord.com/channels/"
                    f"{project['guild_id']}/"
                    f"{project['discord_thread_id']})"
                )

            embed.add_field(
                name=f"#{project['project_id']} — {project['title']}",
                value=value,
                inline=False
            )

        embed.set_footer(
            text="Use /project unfollow to stop following a project."
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @app_commands.command(
        name="unfollow",
        description="Stop following a project."
    )
    async def unfollow(
        self,
        interaction: discord.Interaction,
        project_id: int
    ):

        if interaction.guild_id is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return

        if project_id <= 0:
            await interaction.response.send_message(
                "Invalid project ID.",
                ephemeral=True
            )
            return

        try:
            result = await database.unfollow_project(
                project_id=project_id,
                guild_id=interaction.guild_id,
                user_id=interaction.user.id
            )

        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "Could not unfollow this project.",
                ephemeral=True
            )
            return

        outcome = result["result"]

        if outcome == "NOT_FOUND":
            message = "Project not found."

        elif outcome == "NOT_FOLLOWING":
            message = "You aren't following this project."

        else:
            message = (
                f"You've unfollowed **{result['project']['title']}**."
            )

        await interaction.response.send_message(
            message,
            ephemeral=True
        )

    @app_commands.command(
        name="follow",
        description="Follow a published project."
    )
    async def follow(
        self,
        interaction: discord.Interaction,
        project_id: int
    ):

        if interaction.guild_id is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return

        if project_id <= 0:
            await interaction.response.send_message(
                "Invalid project ID.",
                ephemeral=True
            )
            return

        try:
            result = await database.follow_project(
                project_id=project_id,
                guild_id=interaction.guild_id,
                user_id=interaction.user.id
            )

        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "Could not follow this project.",
                ephemeral=True
            )
            return

        outcome = result["result"]

        if outcome == "NOT_FOUND":
            message = "Project not found."

        elif outcome == "NOT_FOLLOWABLE":
            message = (
                "This project is not currently available for following."
            )

        elif outcome == "ALREADY_FOLLOWING":
            message = (
                f"You're already following **{result['project']['title']}**."
            )

        else:
            message = (
                f"You're now following **{result['project']['title']}**!"
            )

        await interaction.response.send_message(
            message,
            ephemeral=True
        )

    @app_commands.command(
        name="publish",
        description="Publish your project draft to the Projects forum."
    )
    async def publish_project(
        self,
        interaction: discord.Interaction,
        project_id: int
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return
        
        if project_id <= 0:
            await interaction.response.send_message(
                "Invalid project ID.",
                ephemeral=True
            )
            return
        try:
            project = await database.get_project(
                project_id=project_id,
                guild_id=interaction.guild_id
            )
        except Exception:
            traceback.print_exc()
            await interaction.response.send_message(
                "Could not retrieve your project.",
                ephemeral=True
            )
            return
        
        if project is None:
            await interaction.response.send_message(
                "Project not found.",
                ephemeral=True
            )
            return
        if str(project["creator_id"]) != str(interaction.user.id):
            await interaction.response.send_message(
                "You can only publish your own projects."
                , ephemeral=True
            )
            return
        if project["status"] != "DRAFT":
            await interaction.response.send_message(
                "Only project drafts can be published.",
                ephemeral=True
            )
            return
        if project["publication_state"] != "NOT_PUBLISHED":
            await interaction.response.send_message(
                "This project is already being published, "
                "published, or requires review.",
                ephemeral=True
            )
            return
        view = PublishConfirmView(
            bot=self.bot,
            project_id=project_id,
            guild_id=interaction.guild_id,
            creator_id=interaction.user.id,
        )
        await interaction.response.send_message(
            content=(
                "**Review your project before publishing.**\n"
                "Confirming will create a public post "
                "in the Projects forum."
            ),
            embed=build_project_embed(project),
            view=view,
            ephemeral=True
        )

    @app_commands.command(
        name="preview",
        description="Preview your project before publishing."
    )
    async def preview_project(
        self,
        interaction:discord.Interaction,
        project_id:int
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return
        
        if project_id <= 0:
            await interaction.response.send_message(
                "Invalid project ID.",
                ephemeral=True
            )
            return
        
        try:
            project = await database.get_project(
                project_id=project_id,
                guild_id=interaction.guild_id
            )
        
        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "Could not retrieve your project.",
                ephemeral=True
            )

            return

        if project is None:
            await interaction.response.send_message(
                "Project not found.",
                ephemeral=True
            )
            return
        
        if str(project["creator_id"]) != str(interaction.user.id):
            await interaction.response.send_message(
                "You can only preview your own projects.",
                ephemeral=True
            )
            return
        
        if project["status"] != "DRAFT":
            await interaction.response.send_message(
                "Only project drafts can be previewed here.",
                ephemeral=True
            )
            return

        embed = build_project_embed(project)

        await interaction.response.send_message(content="**Preview only -- this project has not been published.**",
        embed=embed,
        ephemeral=True
        )

    @app_commands.command(
        name="edit",
        description="Edit one of your project drafts."
    )
    async def edit_project(
        self,
        interaction:discord.Interaction,
        project_id:int
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message("This command must be used inside a server.",
            ephemeral=True
        )
            return
        if project_id <= 0:
            await interaction.response.send_message(
                "Invalid project ID.",
                ephemeral=True
            )
            return
        try:
            project = await database.get_project(
                project_id = project_id,
                guild_id = interaction.guild_id
            )
        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "Could not retrieve the project.",
                ephemeral=True
            )
            return

        if project is None:
            await interaction.response.send_message(
                "Project not found.",
                ephemeral=True
            )
            return
        
        if str(project["creator_id"]) != str(interaction.user.id):
            await interaction.response.send_message(
                "You can only edit your owwn projects.",
                ephemeral=True
            )
            return
        
        if project["status"] != "DRAFT":
            await interaction.response.send_message(
                "Only project drafts can be edited.",
                ephemeral=True
            )
            return
        
        await interaction.response.send_modal(
            ProjectEditModal(project)
        )

    @app_commands.command(
        name="create",
        description="Create a new project draft."
    )

    @app_commands.choices(
        project_type=[
            app_commands.Choice(
                name="Recruiting project",
                value="recruiting"
            ),
            app_commands.Choice(
                name="Showcase project",
                value="showcase"
            )
        ]
    )

    async def create(
        self,
        interaction: discord.Interaction,
        project_type: app_commands.Choice[str]
    ):
        await interaction.response.send_modal(
            ProjectCreateModal(project_type.value)
        )


    @app_commands.command(
        name="list",
        description="View your created projects."
    )
    async def list_projects(
        self,
        interaction: discord.Interaction
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return
        
        try:
            projects = await database.list_creator_projects(
                guild_id=interaction.guild_id,
                creator_id=interaction.user.id,
                limit=10
            )
        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "Could not retrieve your projects.",
                ephemeral=True
            )
            return

        if not projects:
            await interaction.response.send_message(
                "You haven't created any projects yet.",
                ephemeral=True
            )
            return
        
        embed = discord.Embed(
            title="Your Projects",
            color=discord.Color.blurple()
        )

        for project in projects:
            recruitment = (
                "Open"
                if project["recruitment_open"]
                else "Closed"
            )

            value=(
                f"**Status:** {project['status']}\n"
                f"**Type:** {project['project_type']}\n"
                f"**Recruitment:** {recruitment}"
            )

            embed.add_field(
                name=f"#{project['project_id']} -- {project['title']}",
                value=value,
                inline=False
            )

            embed.set_footer(
                text="Use /project view to inspect an individual project."
            )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @app_commands.command(
        name="view",
        description="View a project using its ID."
        )
    async def view_project(
        self,
        interaction: discord.Interaction,
        project_id: int
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return
        if project_id <= 0:
            await interaction.response.send_message(
                "Invalid project ID.",
                ephemeral=True
            )
            return
        try:
            project = await database.get_project(
                project_id=project_id,
                guild_id = interaction.guild_id
            )

        except Exception:
            traceback.print_exc()

            await interaction.response.send_message(
                "Could not retrieve the project.",
                ephemeral=True
            )
            return
        if project is None:
            await interaction.response.send_message(
                "Project not found.",
                ephemeral=True
            )
            return

        if (
            project["status"].upper() == "DRAFT"
            and str(project["creator_id"]) != str(interaction.user.id)
        ):
            await interaction.response.send_message(
                "You cannt view another member's private draft.",
                ephemeral=True
            )
            return
        
        embed = discord.Embed(
            title=project["title"],
            description=project["description"],
            color=discord.Color.blurple()
        )

        embed.add_field(
            name="Project ID",
            value=str(project["project_id"]),
            inline=True
        )

        embed.add_field(
            name="Status",
            value=project["status"],
            inline=True
        )

        embed.add_field(
            name="Type",
            value=project["project_type"].title(),
            inline=True
        )

        if project["project_type"]=="recruiting":
            recruitment = (
                "Open"
                if project["recruitment_open"]
                else "Closed"
            )

            embed.add_field(
                name="Recruitment",
                value=recruitment,
                inline=True
            )
        
        if project["objectives"]:
            embed.add_field(
                name="Created",
                value=project["created_at"],
                inline=False
            )
        
        embed.add_field(
            name="Created",
            value=project["created_at"],
            inline=False
        )

        embed.add_field(
            name="Last updated",
            value=project["created_at"],
            inline=False
        )


        embed.set_footer(
            text=f"Created by Discord user ID: {project['creator_id']}"
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

async def setup(bot):
    target_guild = discord.Object(id=guild_id)

    await bot.add_cog(
        ProjectCog(bot),
        guild=target_guild
    )
