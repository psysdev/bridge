
import asyncio
import traceback

import discord
from discord import app_commands
from discord.ext import commands

import database

from config import (
    guild_id,
    reaction_role_map,
    auto_ban_role_ids
)


class RolesCog(
    commands.GroupCog,
    group_name="roles",
    group_description="Server role management"
):

    def __init__(self, bot):

        self.bot = bot

        self._reaction_lock = asyncio.Lock()



    async def get_bot_member(self, guild):

        bot_member = guild.get_member(self.bot.user.id)

        if bot_member is None:

            bot_member = await guild.fetch_member(
                self.bot.user.id
            )

        return bot_member



    @app_commands.command(
        name="panel",
        description="Create the server's reaction-role panel."
    )
    async def create_panel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel
    ):

        if interaction.guild is None:
            await interaction.response.send_message(
                "This command must be used inside a server.",
                ephemeral=True
            )
            return

        # Only administrators or members with Manage Roles
        # can configure the panel.
        if (
            not interaction.user.guild_permissions.manage_roles
            and interaction.user.id != interaction.guild.owner_id
        ):

            await interaction.response.send_message(
                "You need Manage Roles permission.",
                ephemeral=True
            )
            return

        if not reaction_role_map:

            await interaction.response.send_message(
                "No reaction roles have been configured in .env.",
                ephemeral=True
            )
            return

        if (
            set(reaction_role_map.values())
            & auto_ban_role_ids
        ):

            await interaction.response.send_message(
                "Configuration conflict: an auto-ban role cannot "
                "also be a self-assignable reaction role.",
                ephemeral=True
            )
            return

        try:

            bot_member = await self.get_bot_member(
                interaction.guild
            )

            if not bot_member.guild_permissions.manage_roles:

                await interaction.response.send_message(
                    "The bot needs Manage Roles permission.",
                    ephemeral=True
                )
                return

            roles = {}

            for emoji, role_id in reaction_role_map.items():

                role = interaction.guild.get_role(role_id)

                if role is None:
                    raise RuntimeError(
                        f"Role ID {role_id} does not exist!"
                    )

                if role.managed or role.is_default():
                    raise RuntimeError(
                        f"{role.name} cannot be assigned by the bot."
                    )

                if role.position >= bot_member.top_role.position:
                    raise RuntimeError(
                        f"Move the bot's highest role above {role.name}."
                    )

                roles[emoji] = role

            permissions = channel.permissions_for(bot_member)

            required_permissions = [
                "view_channel",
                "send_messages",
                "embed_links",
                "add_reactions",
                "read_message_history"
            ]

            missing = [
                permission
                for permission in required_permissions
                if not getattr(permissions, permission)
            ]

            if missing:

                await interaction.response.send_message(
                    "The bot is missing these channel permissions:\n"
                    + ", ".join(missing),
                    ephemeral=True
                )
                return

            await interaction.response.defer(
                ephemeral=True,
                thinking=True
            )

            embed = discord.Embed(
                title="Choose Your Server Roles",
                description=(
                    "React to this message to receive the "
                    "corresponding role.\n\n"
                    "Remove your reaction to remove the role, "
                    "provided it was originally assigned by the bot."
                ),
                color=discord.Color.blurple()
            )

            for emoji, role in roles.items():

                embed.add_field(
                    name=emoji,
                    value=role.mention,
                    inline=True
                )

            embed.set_footer(
                text="Bridge Bot • Reaction Roles"
            )

            message = None

            try:

                message = await channel.send(
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions.none()
                )

                for emoji in roles:

                    await message.add_reaction(emoji)

                await database.save_reaction_role_panel(
                    interaction.guild.id,
                    channel.id,
                    message.id
                )

            except Exception:

                if message is not None:

                    try:
                        await message.delete()

                    except discord.HTTPException:
                        pass

                raise

            await interaction.followup.send(
                f"Reaction-role panel created successfully!\n"
                f"{message.jump_url}",
                ephemeral=True
            )

            print(
                f"Reaction-role panel registered: {message.id}"
            )

        except Exception as error:

            traceback.print_exc()

            if interaction.response.is_done():

                await interaction.followup.send(
                    f"Could not create reaction-role panel: {error}",
                    ephemeral=True
                )

            else:

                await interaction.response.send_message(
                    f"Could not create reaction-role panel: {error}",
                    ephemeral=True
                )


    async def handle_reaction(self, payload, adding):

        if payload.guild_id is None:
            return

        if payload.user_id == self.bot.user.id:
            return

        async with self._reaction_lock:

            # Retrieve the registered panel.
            panel = await database.get_reaction_role_panel(
                payload.guild_id
            )

            if panel is None:
                return

            if str(panel["message_id"]) != str(payload.message_id):
                return

            emoji = str(payload.emoji)

            role_id = reaction_role_map.get(emoji)

            if role_id is None:
                return

            guild = self.bot.get_guild(payload.guild_id)

            if guild is None:
                return

            member = getattr(payload, "member", None)

            if member is None:

                member = guild.get_member(payload.user_id)

            if member is None:

                try:

                    member = await guild.fetch_member(
                        payload.user_id
                    )

                except discord.NotFound:
                    return

            if member.bot:
                return

            role = guild.get_role(role_id)

            if role is None:
                print(f"Reaction role no longer exists: {role_id}")
                return

            bot_member = await self.get_bot_member(guild)

            if (
                not bot_member.guild_permissions.manage_roles
                or role.managed
                or role.position >= bot_member.top_role.position
            ):

                print(
                    f"Cannot manage reaction role: {role.name}"
                )
                return

            grant = await database.get_reaction_role_grant(
                guild.id,
                payload.message_id,
                member.id,
                emoji
            )

            if adding:

                if grant is not None:
                    return

                already_had_role = role in member.roles

                if not already_had_role:

                    await member.add_roles(
                        role,
                        reason="Bridge Bot reaction role"
                    )

                try:

                    saved = await database.save_reaction_role_grant(
                        guild_id=guild.id,
                        message_id=payload.message_id,
                        user_id=member.id,
                        emoji=emoji,
                        role_id=role.id,
                        bot_assigned=not already_had_role
                    )

                    if not saved:

                        if not already_had_role:

                            await member.remove_roles(
                                role,
                                reason="Reaction-role record already existed"
                            )

                        return

                except Exception:

                    if not already_had_role:

                        await member.remove_roles(
                            role,
                            reason="Reaction-role database rollback"
                        )

                    raise

                print(
                    f"Assigned {role.name} to {member} "
                    f"through reaction."
                )

            else:

                if grant is None:
                    return

                granted_role = guild.get_role(
                    int(grant["role_id"])
                )

                if (
                    grant["bot_assigned"]
                    and granted_role is not None
                    and granted_role in member.roles
                ):

                    await member.remove_roles(
                        granted_role,
                        reason="Bridge Bot reaction role removed"
                    )

                await database.delete_reaction_role_grant(
                    guild.id,
                    payload.message_id,
                    member.id,
                    emoji
                )

                print(
                    f"Removed reaction-role assignment for {member}."
                )


    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):

        try:
            await self.handle_reaction(payload, adding=True)

        except discord.Forbidden as error:
            print(f"Reaction role permission failure: {error}")

        except discord.HTTPException as error:
            print(f"Reaction role API failure: {error}")

        except Exception:
            traceback.print_exc()


    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload):

        try:
            await self.handle_reaction(payload, adding=False)

        except discord.Forbidden as error:
            print(f"Reaction role removal failure: {error}")

        except discord.HTTPException as error:
            print(f"Reaction role API failure: {error}")

        except Exception:
            traceback.print_exc()


    async def enforce_auto_ban(self, member, source):

        if not auto_ban_role_ids:
            return

        member_role_ids = {
            role.id
            for role in member.roles
        }

        matched_roles = (
            member_role_ids & auto_ban_role_ids
        )

        if not matched_roles:
            return

        if member.id == member.guild.owner_id:

            print(
                f"Auto-ban skipped: {member.id} is the server owner."
            )
            return

        if self.bot.user and member.id == self.bot.user.id:
            return

        bot_member = await self.get_bot_member(member.guild)

        if not bot_member.guild_permissions.ban_members:

            print(
                "AUTO-BAN FAILURE: Bot needs Ban Members permission!"
            )
            return

        reason = (
            "Automatic ban: member has prohibited role(s): "
            + ", ".join(str(role_id) for role_id in matched_roles)
            + f". Detected through {source}."
        )

        try:

            await member.ban(
                reason=reason,
                delete_message_seconds=0
            )

            print(
                f"AUTO-BANNED: {member} ({member.id}) "
                f"for restricted role(s): {matched_roles}"
            )

        except discord.Forbidden as error:

            print(
                f"AUTO-BAN FORBIDDEN for {member.id}: {error}"
            )

        except discord.HTTPException as error:

            print(
                f"AUTO-BAN API FAILURE for {member.id}: {error}"
            )



    @commands.Cog.listener()
    async def on_member_join(self, member):

        await self.enforce_auto_ban(
            member,
            source="member join"
        )



    @commands.Cog.listener()
    async def on_member_update(self, before, after):

        previous_roles = {
            role.id
            for role in before.roles
        }

        current_roles = {
            role.id
            for role in after.roles
        }

        newly_added = current_roles - previous_roles

        prohibited = newly_added & auto_ban_role_ids

        if not prohibited:
            return

        await self.enforce_auto_ban(
            after,
            source="role assignment"
        )



async def setup(bot):

    target_guild = discord.Object(id=guild_id)

    await bot.add_cog(
        RolesCog(bot),
        guild=target_guild
    )
