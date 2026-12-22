"""Admin-created role panels backed by persistent Discord buttons."""

import logging

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)


class RoleToggleButton(discord.ui.DynamicItem[discord.ui.Button], template=r"role_toggle:(?P<role_id>[0-9]{1,20})"):
    """A persistent button that toggles one role and survives bot restarts."""

    def __init__(self, role_id: int):
        self.role_id = role_id
        super().__init__(
            discord.ui.Button(
                label="Get / Remove Role",
                style=discord.ButtonStyle.primary,
                custom_id=f"role_toggle:{role_id}",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match.group("role_id")))

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("This role panel can only be used in its server.", ephemeral=True)
            return

        role = guild.get_role(self.role_id)
        if role is None:
            await interaction.response.send_message(
                "This role is no longer available. Please contact a server administrator.",
                ephemeral=True,
            )
            return

        bot_member = guild.get_member(interaction.client.user.id)
        if bot_member is None or not bot_member.guild_permissions.manage_roles or role >= bot_member.top_role:
            await interaction.response.send_message(
                "I can no longer manage this role. Please ask an administrator to check my role permissions and hierarchy.",
                ephemeral=True,
            )
            return

        member = interaction.user
        try:
            if role in member.roles:
                await member.remove_roles(role, reason="Self-service role panel toggle")
                result = f"Removed {role.name} from your roles."
            else:
                await member.add_roles(role, reason="Self-service role panel toggle")
                result = f"Added {role.name} to your roles."
        except discord.Forbidden:
            result = "I don't have permission to update your roles. Please contact a server administrator."
        except discord.HTTPException:
            logger.exception("Failed to toggle role %s for member %s", role.id, member.id)
            result = "Discord couldn't update your role just now. Please try again shortly."

        await interaction.response.send_message(result, ephemeral=True)


def _is_admin(member: discord.Member) -> bool:
    """Only the configured Administrator rank or Discord administrators may create panels."""
    return member.guild_permissions.administrator or any(
        role.name == "Administrator" for role in member.roles
    )


async def setup_reaction_role_commands(bot: commands.Bot):
    """Register the persistent button handler and panel-creation slash command."""
    if not getattr(bot, "_role_toggle_handler_registered", False):
        bot.add_dynamic_items(RoleToggleButton)
        bot._role_toggle_handler_registered = True

    @bot.tree.command(name="reactionrole", description="Create a button panel that lets members toggle a role")
    @app_commands.describe(
        role="The role members can add or remove",
        button_text="Text displayed on the role button",
        title="Optional panel title",
        description="Optional panel description",
        emoji="Optional emoji displayed on the button",
        channel="Channel to post the panel in (defaults to this channel)",
    )
    async def reaction_role(
        interaction: discord.Interaction,
        role: discord.Role,
        button_text: app_commands.Range[str, 1, 80],
        title: app_commands.Range[str, 1, 256] = None,
        description: app_commands.Range[str, 1, 4000] = None,
        emoji: app_commands.Range[str, 1, 100] = None,
        channel: discord.TextChannel = None,
    ):
        member = interaction.user
        if not isinstance(member, discord.Member) or not _is_admin(member):
            await interaction.response.send_message(
                "Only server administrators or members with the Administrator rank can create role panels.",
                ephemeral=True,
            )
            return

        if role.guild.id != interaction.guild_id or role.is_default() or role.managed:
            await interaction.response.send_message("Choose a normal role from this server.", ephemeral=True)
            return

        bot_member = interaction.guild.get_member(bot.user.id)
        if (
            bot_member is None
            or not bot_member.guild_permissions.manage_roles
            or role >= bot_member.top_role
        ):
            await interaction.response.send_message(
                "I need Manage Roles permission, and my highest role must be above the selected role.",
                ephemeral=True,
            )
            return

        target_channel = channel or interaction.channel
        if not isinstance(target_channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("Choose a server text channel for the panel.", ephemeral=True)
            return

        button_emoji = None
        if emoji:
            try:
                button_emoji = discord.PartialEmoji.from_str(emoji)
            except (TypeError, ValueError):
                await interaction.response.send_message("That emoji isn't valid for a button.", ephemeral=True)
                return

        panel_embed = discord.Embed(
            title=title or "Choose your role",
            description=description or f"Press the button below to get or remove {role.mention}.",
            color=discord.Color.blurple(),
        )
        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(
                label=button_text,
                style=discord.ButtonStyle.primary,
                emoji=button_emoji,
                custom_id=f"role_toggle:{role.id}",
            )
        )

        await interaction.response.defer(ephemeral=True)
        try:
            panel_message = await target_channel.send(embed=panel_embed, view=view)
        except discord.Forbidden:
            await interaction.followup.send(
                f"I can't post in {target_channel.mention}. Check my channel permissions.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception("Failed to send role panel to channel %s", target_channel.id)
            await interaction.followup.send("Discord couldn't send the panel. Please try again.", ephemeral=True)
            return

        await interaction.followup.send(
            f"Role panel posted in {target_channel.mention}: {panel_message.jump_url}",
            ephemeral=True,
        )
