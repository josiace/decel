from django.db import migrations

# Prix de départ PROPOSÉS (1 DC = 10 FCFA, bonus sur les gros packs). Modifiables dans l'administration.
PACKS = [('Petit', 500, 50, 1), ('Standard', 1000, 110, 2), ('Confort', 2500, 300, 3), ('Large', 5000, 650, 4)]
PLANS = [('Premium mensuel', 1500, 30, 1), ('Premium annuel', 12000, 365, 2)]


def seed(apps, schema_editor):
    DCPack, Plan = apps.get_model('billing', 'DCPack'), apps.get_model('billing', 'Plan')
    for name, price, dc, pos in PACKS:
        DCPack.objects.get_or_create(name=name, defaults={'price_fcfa': price, 'dc': dc, 'position': pos})
    for name, price, days, pos in PLANS:
        Plan.objects.get_or_create(name=name, defaults={'price_fcfa': price, 'days': days, 'position': pos})


class Migration(migrations.Migration):
    dependencies = [('billing', '0001_initial')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
