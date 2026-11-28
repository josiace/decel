"""Aides « Comment faire » de la page Créer : texte d'origine (modifiable ensuite dans l'admin) et contrôle du lien vidéo."""
from urllib.parse import urlparse

YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'www.youtu.be'}


def is_youtube_url(url):
    p = urlparse(url or '')
    return p.scheme in ('http', 'https') and (p.hostname or '').lower() in YOUTUBE_HOSTS


# (clé, titre, résumé, étapes, qui peut l'utiliser : 'courses' | 'any' | 'catalog')
DEFAULT_GUIDES = [
    ('ajouter', 'Ajouter un contenu', 'Un cours, un TD, un résumé, un ancien sujet ou une vidéo, un par un.',
     "Appuie sur « Ajouter un contenu » et choisis le type.\nChoisis la faculté, la classe, la matière et le chapitre.\nDonne un titre, envoie le PDF (ou écris le texte, ou colle le lien YouTube).\nEnregistre : si tu es contributeur de confiance, c'est en ligne tout de suite, sinon l'équipe valide.",
     'courses'),
    ('csv', 'Import CSV', 'Créer beaucoup d\'examens, cours et TD d\'un seul coup.',
     "Donne tes cours à une IA et demande-lui de répondre au format CSV (le modèle est sur la page d'import).\nEnregistre sa réponse dans un fichier .csv (tu peux en avoir plusieurs).\nEnvoie le ou les fichiers : DECEL te montre un aperçu de ce qui sera créé.\nVérifie l'aperçu, confirme, puis ajoute les PDF des leçons plus tard si tu ne les as pas encore.",
     'any'),
    ('lot', 'PDF en lot', 'Envoyer plusieurs PDF d\'un coup : ils se rattachent aux leçons par leur nom.',
     "Nomme chaque PDF comme la leçon à laquelle il correspond.\nOuvre « PDF en lot » et sélectionne tous les fichiers.\nDECEL les rattache aux leçons qui attendent un PDF.\nLes fichiers sans correspondance restent dans « À compléter ».",
     'courses'),
    ('rapide', 'Dépôt rapide', 'Déposer des PDF : DECEL devine la matière et le chapitre.',
     "Ouvre « Dépôt rapide » et dépose tes PDF.\nDECEL propose une matière et un chapitre pour chacun.\nCorrige les propositions fausses.\nValide : tous les contenus sont créés d'un coup.",
     'courses'),
    ('completer', 'À compléter', 'Les leçons créées par CSV qui n\'ont pas encore leur PDF.',
     "Ouvre « À compléter » : tu vois la liste des leçons sans PDF.\nChoisis une leçon et envoie son PDF.\nLe nombre sur la tuile baisse à chaque PDF ajouté.",
     'courses'),
    ('catalogue', 'Facultés, classes, matières', 'Ajouter ce qui n\'existe pas encore.',
     "Ouvre « Catalogue ».\nCrée d'abord la faculté, puis ses classes.\nAjoute une matière ou un pays si besoin.\nTout apparaît tout de suite dans les formulaires, pour tout le monde.",
     'catalog'),
]
