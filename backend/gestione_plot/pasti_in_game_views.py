"""API giocatore per l'adesione ai pasti in game."""

from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .models import Evento
from .pasti_in_game import (
    DISCLAIMER_PASTI_IN_GAME,
    annulla_adesione,
    eventi_aperti_per_utente,
    salva_adesione,
    serialize_per_giocatore,
)


def _evento_da_payload(raw_id):
    if raw_id in (None, ""):
        return None
    return Evento.objects.filter(pk=raw_id).first()


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def pasti_in_game_miei(request):
    """Eventi a cui l'utente è iscritto, con pasti ancora aperti."""
    return Response(
        {
            "disclaimer": DISCLAIMER_PASTI_IN_GAME,
            "eventi": eventi_aperti_per_utente(request.user),
        }
    )


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def pasti_in_game_salva(request):
    evento = _evento_da_payload(request.data.get("evento_id"))
    if evento is None:
        return Response({"detail": "Evento non trovato."}, status=status.HTTP_404_NOT_FOUND)
    try:
        adesione = salva_adesione(request.user, evento, request.data)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(serialize_per_giocatore(evento, adesione))


@api_view(["DELETE"])
@permission_classes([permissions.IsAuthenticated])
def pasti_in_game_annulla(request):
    raw_id = request.query_params.get("evento_id")
    if raw_id in (None, ""):
        raw_id = request.data.get("evento_id") if isinstance(request.data, dict) else None
    evento = _evento_da_payload(raw_id)
    if evento is None:
        return Response({"detail": "Evento non trovato."}, status=status.HTTP_404_NOT_FOUND)
    try:
        annulla_adesione(request.user, evento)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(status=status.HTTP_204_NO_CONTENT)
