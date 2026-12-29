"""API staff e giocatore per gli enigmi QR."""
from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from gestione_plot.permissions import IsStaffOrMaster
from personaggi.enigma_models import Enigma, EnigmaSessione
from personaggi.enigma_service import (
    EnigmaSalvaError,
    attiva_prossimo,
    cerca_catalogo,
    cerca_qr,
    chiudi_sessione,
    invia_soluzione,
    reset_soluzioni,
    rimuovi_pezzo,
    riordina,
    salva_enigma,
    serializza_staff,
)
from personaggi.models import QrCode
from personaggi.qr_logic import validate_qr_id


def _sessione_del_giocatore(request, sid):
    sessione = get_object_or_404(
        EnigmaSessione.objects.select_related("enigma", "personaggio"),
        pk=sid,
    )
    if sessione.personaggio.proprietario_id != request.user.id and not request.user.is_superuser:
        return None
    return sessione


class EnigmaStaffViewSet(viewsets.ViewSet):
    permission_classes = [IsStaffOrMaster]

    def list(self, request):
        qs = Enigma.objects.select_related("missione").order_by("-id")
        return Response([serializza_staff(enigma) for enigma in qs])

    def retrieve(self, request, pk=None):
        enigma = get_object_or_404(Enigma.objects.select_related("missione"), pk=pk)
        return Response(serializza_staff(enigma, con_risoluzioni=True))

    def create(self, request):
        try:
            enigma = salva_enigma(request.data)
        except EnigmaSalvaError as exc:
            return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializza_staff(enigma), status=status.HTTP_201_CREATED)

    def update(self, request, pk=None):
        enigma = get_object_or_404(Enigma, pk=pk)
        try:
            enigma = salva_enigma(request.data, instance=enigma)
        except EnigmaSalvaError as exc:
            return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializza_staff(enigma, con_risoluzioni=True))

    def partial_update(self, request, pk=None):
        return self.update(request, pk=pk)

    def destroy(self, request, pk=None):
        enigma = get_object_or_404(Enigma, pk=pk)
        enigma.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def reset(self, request, pk=None):
        enigma = get_object_or_404(Enigma, pk=pk)
        return Response(reset_soluzioni(enigma))


class EnigmaCercaQrView(APIView):
    permission_classes = [IsStaffOrMaster]

    def get(self, request):
        return Response(
            cerca_qr(
                q=request.query_params.get("q") or "",
                tipo=request.query_params.get("tipo") or "",
            )
        )


class EnigmaCercaCatalogoView(APIView):
    permission_classes = [IsStaffOrMaster]

    def get(self, request):
        return Response(
            cerca_catalogo(
                kind=request.query_params.get("kind") or "",
                q=request.query_params.get("q") or "",
            )
        )


class EnigmaInviaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sid):
        sessione = _sessione_del_giocatore(request, sid)
        if sessione is None:
            return Response({"error": "Sessione non tua."}, status=status.HTTP_403_FORBIDDEN)
        return Response(invia_soluzione(sessione, request.data))


class EnigmaRiordinaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sid):
        sessione = _sessione_del_giocatore(request, sid)
        if sessione is None:
            return Response({"error": "Sessione non tua."}, status=status.HTTP_403_FORBIDDEN)
        return Response(riordina(sessione, request.data.get("ordine") or []))


class EnigmaRimuoviView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sid):
        sessione = _sessione_del_giocatore(request, sid)
        if sessione is None:
            return Response({"error": "Sessione non tua."}, status=status.HTTP_403_FORBIDDEN)
        qr_id = (request.data.get("qr_code_id") or "").strip()
        return Response(rimuovi_pezzo(sessione, qr_id))


def _richiedente_e_staff(request) -> bool:
    """Staff di campagna, oppure utente Django staff/superuser."""
    user = request.user
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    from gestione_plot.permissions import _get_active_campaign_for_request
    from personaggi.models import (
        CAMPAGNA_ROLE_HEAD_MASTER,
        CAMPAGNA_ROLE_MASTER,
        CAMPAGNA_ROLE_STAFFER,
        CampagnaUtente,
    )

    campagna = _get_active_campaign_for_request(request)
    if campagna is None:
        return False
    ruolo = (
        CampagnaUtente.objects.filter(user=user, campagna=campagna, attivo=True)
        .values_list("ruolo", flat=True)
        .first()
    )
    return ruolo in (CAMPAGNA_ROLE_STAFFER, CAMPAGNA_ROLE_MASTER, CAMPAGNA_ROLE_HEAD_MASTER)


class EnigmaAggiungiView(APIView):
    """Inserisce un QR nella sequenza dal codice. Solo staff: i giocatori scansionano."""

    permission_classes = [IsAuthenticated]

    def post(self, request, sid):
        from personaggi.enigma_service import aggiungi_pezzo

        if not _richiedente_e_staff(request):
            return Response(
                {"error": "Solo lo staff può inserire un QR dal codice."},
                status=status.HTTP_403_FORBIDDEN,
            )
        sessione = _sessione_del_giocatore(request, sid)
        if sessione is None:
            return Response({"error": "Sessione non tua."}, status=status.HTTP_403_FORBIDDEN)
        try:
            qr_pk = validate_qr_id(request.data.get("qr_code_id") or "")
            qr = QrCode.objects.select_related("vista").get(pk=qr_pk)
        except (ValueError, QrCode.DoesNotExist):
            return Response({"error": "QR non trovato."}, status=status.HTTP_404_NOT_FOUND)
        return Response(aggiungi_pezzo(sessione, qr))


class EnigmaChiudiView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sid):
        sessione = _sessione_del_giocatore(request, sid)
        if sessione is None:
            return Response({"error": "Sessione non tua."}, status=status.HTTP_403_FORBIDDEN)
        interrompi = bool(request.data.get("interrompi"))
        return Response(chiudi_sessione(sessione, interrompi=interrompi))


class EnigmaAttivaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sid):
        sessione = _sessione_del_giocatore(request, sid)
        if sessione is None:
            return Response({"error": "Sessione non tua."}, status=status.HTTP_403_FORBIDDEN)
        payload, errore = attiva_prossimo(request, sessione)
        if errore is not None:
            return errore
        return Response(payload)
