"""À quoi sert chaque rubrique de l'admin, en une phrase. Affiché sous le nom de la rubrique et en haut de chaque liste."""

HELP = {
    'accounts.user': "Les comptes : élèves, contributeurs et équipe. Ouvre une fiche pour voir un utilisateur ; en cochant des personnes, tu peux leur envoyer un message ou voir leurs données.",
    'accounts.contributorprofile': "Les contributeurs (ceux qui publient des contenus). Coche « de confiance » : leurs publications partent directement en ligne, sans ta validation.",
    'analytics.pageview': "Une ligne par page vue (sans adresse IP ni nom). Sert aux statistiques d'audience. Effacé automatiquement après 400 jours.",
    'analytics.searchquery': "Ce que les visiteurs tapent dans la recherche. Les recherches sans résultat montrent les contenus qui manquent.",
    'auth.group': "Ensembles de droits pour l'équipe. Tu n'as pas besoin d'y toucher pour l'instant.",
    'billing.dcpack': "Les packs de Digital Coins (DC) que l'élève peut acheter : prix en FCFA et nombre de DC reçus.",
    'billing.paymentrequest': "Les demandes de paiement (Orange Money, Moov, Wave) faites par les élèves. Vérifie la référence puis valide : les DC ou l'abonnement sont ajoutés. Ou refuse en donnant la raison.",
    'billing.paymentsettings': "Les numéros Orange Money, Moov et Wave et les consignes que l'élève voit au moment de payer.",
    'billing.plan': "Les formules d'abonnement proposées (nom, durée, prix).",
    'billing.subscriptionperiod': "Chaque période d'abonnement d'un élève. Créée quand tu valides un paiement ; tu peux en ajouter une à la main pour offrir des jours.",
    'catalog.country': "Les pays proposés dans les formulaires et les filtres.",
    'catalog.gradelevel': "Les classes (années d'étude), chacune rattachée à une faculté.",
    'catalog.subject': "Les matières (Chimie, Pharmacologie…). Les contenus et examens sont classés par matière.",
    'catalog.track': "Les facultés (ex. Médecine). Premier niveau du classement : faculté, classe, matière, puis chapitre.",
    'content.content': "Tous les contenus : cours, TD, résumés, anciens sujets, corrigés et vidéos. Filtre sur « en attente » pour valider ; les actions groupées permettent de tout publier d'un coup.",
    'content.completion': "Les contenus que les élèves ont marqués comme terminés. Alimente les progrès et les badges.",
    'content.purchase': "Les achats de contenus payants faits avec des DC. Sert de preuve et de statistique : on n'y modifie rien.",
    'content.review': "Les notes et avis laissés par les élèves sur un contenu. Supprime un avis abusif.",
    'exams.attempt': "Chaque fois qu'un élève passe un examen : note, date, réponses.",
    'core.theme': "Les thèmes de couleurs. Chaque couleur existe en mode clair et en mode sombre. Le thème « du site » s'applique à tous ; les thèmes « proposés aux abonnés » se choisissent depuis Moi › Apparence. Les couleurs trop peu lisibles sont refusées.",
    'core.helpguide': "Les aides « Comment faire » de la page Créer. Modifie les étapes et colle un lien YouTube : un bouton « Voir la vidéo » apparaît. Décoche « Affichée » pour en masquer une.",
    'core.homeimage': "Les photos de la page d'accueil (5 emplacements). Ajoute un emplacement, choisis l'image : elle est réduite automatiquement. Sans image, la photo d'origine reste.",
    'exams.chapter': "Les chapitres d'une matière et d'une classe (ex. Chapitre 3 : Antibiotiques). Cours, résumés, TD, examens et vidéos s'y rangent. Doublons ? Coche-les et choisis « Fusionner ».",
    'exams.exam': "Les examens QCM (titre, matière, statut). Les questions se modifient à l'intérieur de l'examen ; « en attente » = à valider.",
    'exams.examsettings': "Réglage global des examens : notation « tout ou rien » ou souple, et récompenses en DC.",
    'exams.question': "Les questions des examens, avec leurs choix de réponse et la bonne réponse.",
    'inbox.announcement': "Le bandeau d'information en haut du site : texte, lien, public visé et dates. Désactive-le avec la case « Actif ».",
    'inbox.notification': "Les notifications envoyées aux utilisateurs (la cloche). Consultation seulement.",
    'inbox.thread': "Les conversations avec les utilisateurs. Ouvre une conversation pour répondre ; « À répondre » signale un nouveau message de leur part.",
    'promo.promocode': "Les codes promo qui offrent des DC ou des jours d'abonnement, avec limite d'usage et date d'expiration.",
    'promo.redemption': "Qui a utilisé quel code promo, et quand.",
    'wallet.dctransaction': "Le journal de tous les mouvements de DC (gains, achats, recharges). On ne modifie jamais une ligne : pour corriger, on en ajoute une autre.",
    'wallet.wallet': "Le solde de DC de chaque utilisateur. Ne le modifie pas à la main : passe par une transaction pour garder l'historique.",
}


def help_for(opts):
    return HELP.get(f'{opts.app_label}.{opts.model_name}', '')
