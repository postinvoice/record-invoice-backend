from rest_framework.exceptions import APIException
from rest_framework import status


class MultileDeviceLoggedIn(APIException):
    status_code = status.HTTP_412_PRECONDITION_FAILED
    default_detail = "Device limit exceeded"
    default_code = "precondition_failed"

    def __init__(self, detail=None, otp=None, id=None):
        custom_detail = {
            "message": detail or self.default_detail,
            "otp": otp,
            "user_id": id,
        }
        super().__init__(custom_detail)
        # super().__init__() properly initializes DRF exception
