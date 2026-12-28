"""
Pubblicazione APK shell Android: manifest, download autorizzato, upload staff.
"""

from __future__ import annotations

from urllib.parse import quote

from django.core import signing
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from personaggi.models import (
    CAMPAGNA_ROLE_HEAD_MASTER,
    CAMPAGNA_ROLE_MASTER,
    CAMPAGNA_ROLE_STAFFER,
    CampagnaUtente,
)

from .models import ConfigurazioneSito

MAX_APK_BYTES = 80 * 1024 * 1024
DOWNLOAD_TICKET_SALT = "kor35.android-apk-download"
DOWNLOAD_TICKET_MAX_AGE = 300
DOWNLOAD_MODES = {
    ConfigurazioneSito.ANDROID_APK_DOWNLOAD_OFF,
    ConfigurazioneSito.ANDROID_APK_DOWNLOAD_STAFF,
    ConfigurazioneSito.ANDROID_APK_DOWNLOAD_ALL,
}
STAFF_ROLES = (
    CAMPAGNA_ROLE_STAFFER,
    CAMPAGNA_ROLE_MASTER,
    CAMPAGNA_ROLE_HEAD_MASTER,
)
PUBLISH_ROLES = (
    CAMPAGNA_ROLE_MASTER,
    CAMPAGNA_ROLE_HEAD_MASTER,
)


def user_is_kor35_staff(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    return CampagnaUtente.objects.filter(user=user, ruolo__in=STAFF_ROLES, attivo=True).exists()


def user_can_publish_android_apk(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    return CampagnaUtente.objects.filter(user=user, ruolo__in=PUBLISH_ROLES, attivo=True).exists()


def _apk_file_ready(config: ConfigurazioneSito) -> bool:
    field = config.android_apk_file
    if not field:
        return False
    try:
        return bool(field.name) and field.storage.exists(field.name)
    except Exception:
        return False


def user_can_download_android_apk(user, config: ConfigurazioneSito) -> bool:
    mode = config.android_apk_download or ConfigurazioneSito.ANDROID_APK_DOWNLOAD_OFF
    if mode == ConfigurazioneSito.ANDROID_APK_DOWNLOAD_OFF:
        return False
    if not _apk_file_ready(config):
        return False
    if mode == ConfigurazioneSito.ANDROID_APK_DOWNLOAD_ALL:
        return True
    if mode == ConfigurazioneSito.ANDROID_APK_DOWNLOAD_STAFF:
        return user_is_kor35_staff(user)
    return False


def build_android_apk_manifest(request) -> dict:
    config = ConfigurazioneSito.get_config()
    can_download = user_can_download_android_apk(request.user, config)
    payload = {
        "download_mode": config.android_apk_download,
        "available": can_download,
        "file_present": _apk_file_ready(config),
        "version_name": config.android_apk_version_name or "",
        "version_code": int(config.android_apk_version_code or 0),
        "updated_at": (
            config.android_apk_updated_at.isoformat()
            if config.android_apk_updated_at
            else None
        ),
        "download_url": "/api/plot/api/android-app/download/" if can_download else "",
        "ticket_url": "/api/plot/api/android-app/ticket/" if can_download else "",
        "page_url": "/android",
        "platform": "android",
    }
    return payload


class AndroidAppManifestView(APIView):
    """Manifest pubblico: nasconde URL download se l'utente non è autorizzato."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response(build_android_apk_manifest(request))


def _ticket_allows_download(request, config: ConfigurazioneSito) -> bool:
    raw = str(request.GET.get("ticket") or "").strip()
    if not raw:
        return False
    try:
        signing.TimestampSigner(salt=DOWNLOAD_TICKET_SALT).unsign(
            raw, max_age=DOWNLOAD_TICKET_MAX_AGE
        )
    except signing.BadSignature:
        return False
    mode = config.android_apk_download or ConfigurazioneSito.ANDROID_APK_DOWNLOAD_OFF
    return mode != ConfigurazioneSito.ANDROID_APK_DOWNLOAD_OFF and _apk_file_ready(config)


class AndroidAppDownloadTicketView(APIView):
    """Emette un ticket breve: la WebView Android non invia il token sulle navigazioni."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        config = ConfigurazioneSito.get_config()
        if not user_can_download_android_apk(request.user, config):
            raise Http404("APK Android non disponibile.")
        ticket = signing.TimestampSigner(salt=DOWNLOAD_TICKET_SALT).sign("ok")
        return Response(
            {
                "download_url": f"/api/plot/api/android-app/download/?ticket={quote(ticket, safe='')}",
                "expires_in": DOWNLOAD_TICKET_MAX_AGE,
            }
        )


class AndroidAppDownloadView(APIView):
    """Scarica l'APK solo se la policy di pubblicazione lo consente."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        config = ConfigurazioneSito.get_config()
        allowed = user_can_download_android_apk(request.user, config) or _ticket_allows_download(
            request, config
        )
        if not allowed:
            raise Http404("APK Android non disponibile.")
        apk = config.android_apk_file
        filename = "kor35-android.apk"
        response = FileResponse(
            apk.open("rb"),
            as_attachment=True,
            filename=filename,
            content_type="application/vnd.android.package-archive",
        )
        return response


class StaffAndroidAppView(APIView):
    """Dashboard staff: visibilità download + caricamento APK."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _deny_unless_publisher(self, request):
        if not user_can_publish_android_apk(request.user):
            return Response(
                {"detail": "Solo Master, Head Master o admin possono gestire l'APK Android."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def get(self, request):
        denied = self._deny_unless_publisher(request)
        if denied is not None:
            return denied
        config = ConfigurazioneSito.get_config()
        data = build_android_apk_manifest(request)
        data["can_publish"] = True
        data["download_mode"] = config.android_apk_download
        return Response(data)

    def patch(self, request):
        denied = self._deny_unless_publisher(request)
        if denied is not None:
            return denied
        config = ConfigurazioneSito.get_config()
        mode = request.data.get("download_mode", config.android_apk_download)
        mode = str(mode or "").strip().lower()
        if mode not in DOWNLOAD_MODES:
            return Response(
                {"detail": "download_mode deve essere off, staff oppure all."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        config.android_apk_download = mode
        if "version_name" in request.data:
            config.android_apk_version_name = str(request.data.get("version_name") or "").strip()[:32]
        if "version_code" in request.data:
            try:
                config.android_apk_version_code = max(0, int(request.data.get("version_code") or 0))
            except (TypeError, ValueError):
                return Response(
                    {"detail": "version_code deve essere un intero."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        config.save()
        return Response(build_android_apk_manifest(request))

    def post(self, request):
        denied = self._deny_unless_publisher(request)
        if denied is not None:
            return denied
        upload = request.FILES.get("apk")
        if upload is None:
            return Response({"detail": "File apk mancante."}, status=status.HTTP_400_BAD_REQUEST)
        name = str(getattr(upload, "name", "") or "").lower()
        if not name.endswith(".apk"):
            return Response({"detail": "Il file deve avere estensione .apk."}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size and upload.size > MAX_APK_BYTES:
            return Response({"detail": "APK troppo grande (max 80 MB)."}, status=status.HTTP_400_BAD_REQUEST)

        config = ConfigurazioneSito.get_config()
        version_name = str(request.data.get("version_name") or config.android_apk_version_name or "").strip()[:32]
        try:
            version_code = int(request.data.get("version_code") or config.android_apk_version_code or 0)
        except (TypeError, ValueError):
            return Response({"detail": "version_code deve essere un intero."}, status=status.HTTP_400_BAD_REQUEST)
        if version_code <= 0 or not version_name:
            return Response(
                {"detail": "Indica version_name e version_code dell'APK caricato."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if config.android_apk_file:
            config.android_apk_file.delete(save=False)
        config.android_apk_file = upload
        config.android_apk_version_name = version_name
        config.android_apk_version_code = version_code
        config.android_apk_updated_at = timezone.now()
        if "download_mode" in request.data:
            mode = str(request.data.get("download_mode") or "").strip().lower()
            if mode in DOWNLOAD_MODES:
                config.android_apk_download = mode
        config.save()
        return Response(build_android_apk_manifest(request), status=status.HTTP_201_CREATED)
