from django.db import migrations

COUNTRIES = [
    ('ML', 'Mali'), ('SN', 'Sénégal'), ('CI', "Côte d'Ivoire"), ('BF', 'Burkina Faso'),
    ('GN', 'Guinée'), ('NE', 'Niger'), ('TG', 'Togo'), ('BJ', 'Bénin'), ('MR', 'Mauritanie'),
    ('CM', 'Cameroun'), ('GA', 'Gabon'), ('CD', 'République démocratique du Congo'),
    ('MG', 'Madagascar'), ('MA', 'Maroc'), ('TN', 'Tunisie'), ('DZ', 'Algérie'),
    ('FR', 'France'), ('BE', 'Belgique'), ('CH', 'Suisse'), ('CA', 'Canada'), ('XX', 'Autre'),
]
LEVELS = [
    '9ème année', '10ème année', '11ème année', 'Terminale', 'Baccalauréat',
    'Licence 1', 'Licence 2', 'Licence 3', 'Master 1', 'Master 2', 'Doctorat', 'Autre',
]


def seed(apps, schema_editor):
    Country = apps.get_model('catalog', 'Country')
    GradeLevel = apps.get_model('catalog', 'GradeLevel')
    for code, name in COUNTRIES:
        Country.objects.get_or_create(code=code, defaults={'name': name})
    for order, name in enumerate(LEVELS, start=1):
        GradeLevel.objects.get_or_create(name=name, defaults={'order': order})


class Migration(migrations.Migration):
    dependencies = [('catalog', '0001_initial')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
