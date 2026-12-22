"""Role management command registration."""


async def setup_registered_role_commands(bot):
    """Register automation and role-management commands."""
    from role_manager import setup_role_management
    from reaction_roles import setup_reaction_role_commands

    await setup_role_management(bot)
    await setup_reaction_role_commands(bot)
