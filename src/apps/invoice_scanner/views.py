import base64

from django.conf import settings
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.invoice_scanner.services import MAX_FILE_BYTES, extract_invoice_fields


class ScanFallbackView(APIView):
    """Proxy that sends a scanned invoice image to the free Hugging Face serverless
    DocVQA model and returns a normalized JSON schema of extracted fields.

    Accepts either a multipart ``invoice_file`` or a JSON ``base64_image`` payload.
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def post(self, request):
        uploaded = request.FILES.get("invoice_file")
        image_bytes = None

        if uploaded is not None:
            image_bytes = uploaded.read()
        else:
            base64_image = request.data.get("base64_image")
            if not base64_image and isinstance(request.data.get("inputs"), dict):
                base64_image = request.data.get("inputs", {}).get("image")
            if base64_image:
                try:
                    image_bytes = base64.b64decode(base64_image)
                except (ValueError, TypeError):
                    image_bytes = None

        if not image_bytes:
            return Response(
                {"success": False, "error": "No image payload provided"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if len(image_bytes) > MAX_FILE_BYTES:
            return Response(
                {"success": False, "error": "Image exceeds the 8 MB safety limit"},
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )

        if not getattr(settings, "HUGGING_FACE_TOKEN", ""):
            return Response(
                {
                    "success": False,
                    "error": "Cloud AI is not configured (missing HUGGING_FACE_TOKEN)",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        requested_fields = request.data.get("requested_fields")
        data, missing = extract_invoice_fields(image_bytes, requested_fields)

        if data:
            return Response(
                {
                    "success": True,
                    "data": data,
                    "message": "Partial extraction" if missing else "Cloud extraction complete",
                    "missing_fields": missing,
                }
            )

        return Response(
            {
                "success": False,
                "error": "Cloud AI could not extract any field from this image",
                "missing_fields": missing,
            },
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )