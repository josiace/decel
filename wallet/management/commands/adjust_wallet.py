from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from wallet import services
from wallet.models import DCTransaction


class Command(BaseCommand):
    help = "Crédite (+) ou débite (-) un portefeuille, avec une raison obligatoire (tracée dans le registre)."

    def add_arguments(self, parser):
        parser.add_argument('email')
        parser.add_argument('amount', type=int, help='Positif pour créditer, négatif pour débiter')
        parser.add_argument('reason')

    def handle(self, email, amount, reason, **options):
        user = User.objects.filter(email__iexact=email).first()
        if not user:
            raise CommandError(f'Aucun utilisateur avec {email}.')
        if amount == 0:
            raise CommandError('Le montant ne peut pas être zéro.')
        try:
            op = services.credit if amount > 0 else services.debit
            tx = op(user, abs(amount), DCTransaction.Kind.ADJUSTMENT, f'Ajustement : {reason}')
        except services.WalletError as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.SUCCESS(f'{user.email} : {amount:+d} DC, nouveau solde {tx.balance_after} DC.'))
