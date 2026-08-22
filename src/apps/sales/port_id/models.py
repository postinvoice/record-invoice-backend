from django.db import models
from django.conf import settings

class UserPortfolio(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="portfolios",
    )
    name = models.CharField(max_length=255, default="Default Portfolio")
    email = models.EmailField(null=True, blank=True)
    pin = models.CharField(max_length=4, null=True, blank=True)
    is_default = models.BooleanField(default=False)
    is_initial_default = models.BooleanField(default=False)
    archive = models.BooleanField(default=False)

    class Meta:
        db_table = '"account_data"."user_protfolio"'

    def __str__(self):
        return f"{self.name} ({self.user.username})"

def get_active_portfolio(user):
    portfolio = UserPortfolio.objects.filter(user=user, is_default=True, archive=False).first()
    if not portfolio:
        portfolio = UserPortfolio.objects.filter(user=user, archive=False).first()
        if portfolio:
            portfolio.is_default = True
            portfolio.save()
        else:
            portfolio = UserPortfolio.objects.create(
                user=user,
                name="Default Portfolio",
                is_default=True,
                is_initial_default=True
            )
    return portfolio
