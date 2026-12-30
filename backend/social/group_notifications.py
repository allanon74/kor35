"""Notifiche per inviti ai gruppi InstaFame."""

from __future__ import annotations

import logging

from social.display_names import social_display_name

logger = logging.getLogger(__name__)


def instafame_group_deep_link_path(group_id) -> str:
    """Path relativo verso la tab Gruppi di InstaFame."""
    if not group_id:
        return "/app/social?vista=gruppi"
    return f"/app/social?vista=gruppi&gruppo={int(group_id)}"


def notify_social_group_invite(*, group, target, invited_by, membership_status: str) -> None:
    """Push al proprietario del personaggio invitato."""
    if not group or not target:
        return
    user = getattr(target, "proprietario", None)
    if not user:
        return
    inviter_name = social_display_name(invited_by) if invited_by else "Qualcuno"
    group_name = group.nome or "un gruppo"
    if membership_status == "ACTIVE":
        body = f"{inviter_name} ti ha aggiunto al gruppo «{group_name}» di InstaFame."
        head = "Gruppo InstaFame"
    else:
        body = f"{inviter_name} ti ha invitato nel gruppo «{group_name}» di InstaFame."
        head = "Invito gruppo InstaFame"
    try:
        from personaggi.notify import notify_user

        notify_user(
            user,
            category="social",
            head=head,
            body=body,
            url=instafame_group_deep_link_path(group.id),
        )
    except Exception:
        logger.exception(
            "Notifica invito gruppo InstaFame fallita (group=%s target=%s)",
            getattr(group, "id", None),
            getattr(target, "id", None),
        )
