# DECEL 2 — Phases 1 et 2 : socle et portefeuille

Nouveau projet, construit sur une base saine. Il ne reprend aucune donnée de l'ancien DECEL.
Contenu : comptes, catalogue (matières, pays, niveaux), design premium, application installable (PWA), hors ligne, et **portefeuille de DC** (phase 2). 49 tests.

## Lancer en local

Windows (PowerShell) :

    python -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py createsuperuser
    python manage.py runserver

Linux / Mac : même chose, avec `source venv/bin/activate`.

Ouvre http://127.0.0.1:8000 . Aucune configuration : SQLite, mode développement.
(Si `psycopg2-binary` ne s'installe pas sous Windows, ignore l'erreur : il ne sert qu'en production.)

Lancer les tests :

    python manage.py test

## Donner les droits de contributeur

Administration (http://127.0.0.1:8000/admin/) → Utilisateurs → ouvre un utilisateur → section « Contributeur » en bas → ajoute. Il peut alors ouvrir **Catalogue** depuis son accueil pour créer matières, pays et niveaux (immédiatement visibles pour tous).

## Ce qui est fait

- **Connexion par e-mail** (pas de nom d'utilisateur). Inscription avec pays et niveau, profil modifiable, déconnexion sécurisée (POST).
- **Catalogue** : matières, pays, niveaux dans des tables liées par clés étrangères (plus de texte libre). Pays et niveaux de départ déjà chargés ; **aucune matière** : tu les crées.
- **Contributeur** : propriété `user.is_contributor` (sans parenthèses, pour éviter l'ancien bug), trois droits séparés (cours, examens, contenu communautaire).
- **Design** repris de la refonte : léger, clair/sombre, aucune dépendance à internet.
- **PWA** : installable, page hors ligne, service worker.
- **Navigation** : la barre du bas ne montre que les sections qui existent ; elle se complète toute seule quand les phases suivantes arrivent (`core/navigation.py`).
- **Réglages séparés** : `config/settings/local.py` (ta machine) et `prod.py` (variables d'environnement obligatoires, aucun secret par défaut).

## Phase 2 : le portefeuille (DC)

L'argent est la partie la plus risquée : elle est construite seule, avant les cours payants, avec ces protections.

- **Registre unique** (`wallet/services.py`) : tout mouvement de DC passe par là, nulle part ailleurs.
- **Registre infalsifiable** : une transaction ne se modifie ni ne se supprime (même en masse) ; l'administration est en lecture seule. Le solde est toujours égal à la somme du registre (testé).
- **Solde jamais négatif**, garanti aussi par la base de données.
- **Pas de double dépense** : le portefeuille est verrouillé pendant l'opération. Un test lance 20 achats simultanés avec un solde pour 5 : seuls 5 passent. J'ai vérifié que ce test échoue (20 passent) si on retire le verrou.
- **Pas de double paiement** : un double clic ou un rejeu ne débite qu'une fois (clé d'idempotence).
- **Montants entiers** uniquement ; commission du créateur de 75 % calculée en entiers (création + plateforme = prix, toujours).
- **Règles chiffrées** (commission, récompenses, XP) dans un seul fichier : `core/rules.py`.
- **Page « Portefeuille »** (solde + historique, chacun voit seulement le sien) et solde dans l'en-tête.
- **Urgence** : `python manage.py adjust_wallet email@exemple.com 50 "raison"` crédite ou débite en laissant une trace.

### Tester sur PostgreSQL (recommandé avant toute mise en ligne)

Sur SQLite (local) le test de concurrence est ignoré, car SQLite ne verrouille pas les lignes. Avec PostgreSQL installé :

    createdb decel2_test
    set DJANGO_SETTINGS_MODULE=config.settings.test_pg      (Windows)  /  export ... (Linux)
    python manage.py test

## Phase 3 : cours, TD et corrigés

- **Un seul modèle** `Content` (cours, TD, corrigé d'un TD), avec statut brouillon / publié / archivé.
- **Contributeur** (`/contributeur/`) : crée, modifie, publie, retire du catalogue. Il peut ajouter une matière, un pays ou un niveau depuis le formulaire. Un corrigé ne se crée que depuis son TD (auteur ou équipe).
- **Élève** (`/apprendre/`) : liste filtrable (recherche, type, matière, pays, niveau, prix), détail, achat en DC, lecteur PDF/image/texte, bouton « J'ai terminé », avis de 1 à 5.
- **Fichiers privés** : jamais d'adresse publique, servis uniquement par `/fichiers/contenu/<id>/` après vérification des droits. En production il faudra un stockage privé persistant (bucket), le disque de Render est effacé à chaque déploiement.
- **Envois contrôlés** : extension, taille (25 Mo), contenu réel (un faux PDF ou une fausse image est refusé). Images redimensionnées.
- **Argent** : achat unique (double clic = débit unique), le vendeur reçoit 75 %, prix payé figé : modifier le prix plus tard ne change rien pour les acheteurs. Retirer un contenu du catalogue ne le retire pas à ceux qui l'ont acheté. Un contenu publié ou vendu ne peut pas être supprimé.
- **SEO** : URL avec titre (redirection 301 si le titre change), JSON-LD `LearningResource`, balises canoniques, `sitemap.xml` (publiés seulement), `robots.txt`, pages filtrées en noindex.
- **Hors ligne** : le contenu lu peut être enregistré pour lecture sans connexion.
- **Tests** : 94 tests, tous verts sur SQLite et PostgreSQL. Scénario navigateur validé (création, publication, achat, lecture, terminé, accès fichier refusé sans compte).

## Phase 4 : examens

- **Passage** (`/examens/`) : questions à choix multiples avec photos, durée facultative (compte à rebours, remise automatique), **sauvegarde automatique** à chaque case cochée, reprise exacte après coupure ou fermeture de l'onglet. À la remise, l'état du formulaire fait foi : même une réponse cochée hors ligne est comptée.
- **Notation** (`exams/scoring.py`, un seul endroit) : tout ou rien par défaut. Mode souple : moitié des points si une partie des bonnes réponses est cochée sans aucune fausse. Réglage global dans l'administration (« Réglage des examens »), modifiable question par question. Points comptés en demi-points entiers.
- **Résultats figés** : chaque réponse garde la règle et les bonnes réponses du jour de la remise. Changer le mode global plus tard ne modifie aucune note passée. Si l'auteur corrige une erreur, le bouton « Recalculer les notes » met à jour les tentatives déjà remises (avec la règle figée de chacune).
- **Réussite** décidée sur la valeur exacte (66,67 % ne valide pas un seuil de 67 %), affichage arrondi.
- **Correction** avec explications, bonnes réponses, ta réponse. **Mes erreurs** : dernière réponse fausse à chaque question, disparaît quand tu la réussis.
- **Espace contributeur** (`/contributeur/examens/`) : examen, questions, jusqu'à 8 propositions (une ou plusieurs justes), photo (contrôlée, privée), contrôles avant publication, archivage.
- **Import CSV** : modèle téléchargeable, texte prêt à donner à une IA, tout ou rien avec le numéro de chaque ligne fautive, questions importées dans un examen brouillon.
- **Sécurité** : les bonnes réponses ne sont jamais envoyées au navigateur avant la remise ; chacun ne voit que ses tentatives ; photos servies après contrôle des droits ; une seule tentative en cours par élève et par examen (garanti par la base).
- **Tests** : 143 tests (SQLite et PostgreSQL) et scénario navigateur (import, publication, passage, coupure réseau, correction).
- **Limite connue** : le passage d'un examen demande une connexion au moment de la remise ; la lecture hors ligne concerne les cours et TD.

## Phase 4 bis : import en lot (CSV universel)

Page `/contributeur/import/` (lien « Import en lot » sur l'accueil du contributeur).

- **Un seul CSV** peut créer des examens (lignes `question`), des cours, des TD et des corrigés, dans plusieurs matières, pays et niveaux. Colonne `type` obligatoire : `question`, `cours`, `td`, `corrige`.
- **Souplesse** : `matiere`, `pays`, `niveau` sont facultatifs dans chaque ligne ; une cellule vide prend la valeur par défaut choisie dans le formulaire. Noms reconnus sans tenir compte des majuscules ni des accents. Les lignes d'un même `examen` forment un seul examen.
- **PDF et photos** : ZIP facultatif ; le nom du fichier va dans la colonne `fichier`. Rien n'est jamais extrait sur le disque ; chaque fichier est vérifié sur son contenu réel (un faux PDF est refusé). Un cours sans texte ni fichier devient un brouillon « à compléter » (impossible à publier tant qu'il est vide) : ajoute le PDF ensuite.
- **Deux temps** : vérification complète et prévisualisation (« 2 examens, 14 questions, 3 cours… »), puis confirmation. À la confirmation tout est revérifié, car la base a pu changer entre-temps. Tout ou rien, tout en brouillon.
- **Catalogue** : une matière ou un niveau inconnu est créé après confirmation (réservé à ceux qui gèrent le catalogue) ; un pays inconnu est refusé.
- **Garde-fous** : doublons refusés (sauf case cochée), droits vérifiés par type de ligne, limites (5 Mo de CSV, 1000 lignes, 50 000 caractères par texte, 300 fichiers dans le ZIP), envois en attente supprimés après 24 h.
- **Texte pour l'IA** et modèle CSV fournis dans la page.
- **Tests** : 175 au total, verts sur SQLite et PostgreSQL ; essai navigateur avec ZIP.

## Phase 5 : motivation

Pages `/progres/` et `/classement/` (onglet « Progrès » de la barre de navigation).

- **XP et niveaux** : cours terminé 20 XP, TD 40, corrigé 10 ; examen : 10 XP par question entièrement juste, **à la première tentative seulement** (refaire ne rapporte pas d'XP). Niveau n atteint à 100 x (n-1)² XP. Valeurs dans `core/rules.py`.
- **Série** : jours consécutifs avec une activité qui compte. Une série non prolongée depuis plus d'un jour s'affiche à zéro.
- **Badges** (8) : catalogue dans `engagement/badges.py`, ajouter un badge = une ligne.
- **Récompense en DC pour un examen** : examen d'au moins 5 questions, note d'au moins 50 %, puis nouveau paiement seulement si la note progresse de 10 points sur la meilleure note déjà payée, 3 paiements maximum par examen, 20 DC maximum par jour. Rien sur son propre examen, rien pour une copie blanche. Les montants passent par le portefeuille (clé d'idempotence : jamais deux paiements pour la même tentative).
- **Classement** : 7 derniers jours ou depuis le début ; prénom + initiale du nom seulement ; chacun peut ne pas y apparaître. Égalité = même rang.
- **Recommandations** : règles simples. On pousse les matières où la moyenne est la plus basse (examens pas encore passés d'abord, cours non terminés), sinon les contenus récents.
- **Fiabilité** : un incident dans la motivation ne bloque jamais une lecture ni une remise d'examen. Le plafond journalier est protégé contre les remises simultanées (test PostgreSQL vérifié : sans le verrou, 60 DC au lieu de 20).
- **Tests** : 220 au total, verts sur SQLite et PostgreSQL ; essai navigateur (examen, XP, classement, portefeuille).
- **Pas encore fait** : bonus quotidien de connexion et boucliers de série (valeurs déjà dans `core/rules.py`).

## Phase 6a : recharges et abonnement (paiement mobile, validation manuelle)

Pages `/recharger/` et `/mes-paiements/` (bouton « Recharger ou s'abonner » dans le portefeuille).

- **Parcours** : l'élève choisit un pack de DC ou la formule Premium, envoie l'argent par Orange Money, Moov Money ou Wave au numéro affiché, puis recopie la référence du SMS. La demande reste « en attente » ; **rien n'est crédité automatiquement**.
- **Validation** : dans l'administration (« Demandes de paiement »), actions « Valider » (crédite les DC ou active l'abonnement) et « Refuser » (l'élève voit la raison). Une demande ne peut être traitée qu'une fois, même si deux personnes cliquent en même temps (test PostgreSQL).
- **Prix et numéros modifiables sans code** : admin « Packs de DC », « Formules d'abonnement », « Réglage des paiements » (numéros, nom du compte, consignes, contact). Prix de départ proposés (à ajuster) : 1 DC = 10 FCFA avec bonus sur les gros packs ; Premium 1 500 FCFA / 30 jours et 12 000 FCFA / 365 jours.
- **Anti-fraude** : une référence de transaction ne peut servir qu'une fois (sauf si la demande a été refusée) ; 3 demandes en attente maximum par élève ; montants copiés au moment de la demande (changer un prix ne modifie pas une demande en cours).
- **Abonnement** : un renouvellement s'ajoute à la fin de la période en cours. `billing.services.is_subscriber(user)` est le test qui ouvrira les graphiques et analyses (phase 6b) ; l'équipe y a accès.
- **À venir** : Stripe (cartes), codes promo, graphiques et analyses, blog, communauté, parrainage.
- **Tests** : plus de 240 au total, verts sur SQLite et PostgreSQL. Deux tests de propreté empêchent de livrer un champ sans `type` (il s'afficherait sans style).

## Phase 6b — Analyses et visualisation

- `/analyses/` (élève) : chiffres clés gratuits ; **graphiques réservés aux abonnés** (le personnel compte comme abonné) : courbe d'évolution, moyenne par matière, points faibles par chapitre, place parmi les autres (anonyme, affichée seulement si au moins 5 participants ; l'auteur de l'examen est exclu). Pour un non-abonné, aucune donnée de graphique n'est envoyée au navigateur.
- `/analyses/contributeur/` : gains, ventes, participants gratuits ; détail par examen (moyenne, taux de réussite, 3 questions les plus ratées) et par contenu réservé aux abonnés.
- Administration : sur la fiche et dans la liste des utilisateurs, bouton « Voir les graphiques et données » vers `/gestion/utilisateurs/<id>/` (personnel uniquement) : graphiques, solde, abonnement, paiements, dernières tentatives, activité de contributeur.
- Chapitres : chaque question peut être rattachée à un chapitre (champ « chapitre » dans le formulaire et colonne `chapitre` des deux imports CSV). Seuils modifiables en tête de `insights/services.py`.
- Graphiques : Chart.js embarqué (aucun accès internet), alternative en tableau texte.

## Phase 6c — Codes promo

- Admin → « Codes promo » : créer un code (lettres/chiffres, mis en majuscules), choisir **DC offerts** ou **jours d'abonnement offerts**, la quantité, le nombre d'utilisations maximum au total, une date de fin facultative, actif oui/non. Une fois créé, l'offre ne se modifie plus (désactive et crée un autre code). Pas de suppression.
- Élève : `/code-promo/` (lien depuis la page Recharger). Un code par personne une seule fois ; les jours d'abonnement s'ajoutent à la fin de l'abonnement en cours.
- Sécurité : message identique pour code inconnu/expiré/épuisé ; 5 essais ratés par heure et par personne, ensuite blocage d'une heure ; plafond d'utilisations tenu même en parallèle (verrou, testé sur PostgreSQL) ; DC crédités une seule fois (clé d'idempotence).
- Stripe : reporté.

## Cours lié et refonte de lisibilité

- **Cours lié** : un TD (et un examen) peut pointer vers un cours. L'élève voit un bouton « Lire le cours associé » / « Réviser avec le cours » (aussi sur la page résultat) ; le cours affiche en retour « S'entraîner sur ce cours ». Un corrigé reprend le cours de son TD. Le lien n'apparaît que si le cours est publié.
- **Dans le CSV** : colonne `cours` (titre du cours) sur une ligne `td` ou sur la première ligne d'un examen. Cherché dans le fichier, puis dans tes cours ; s'il n'existe pas encore, une fiche de cours **brouillon « à compléter »** est créée : tu n'as plus qu'à y ajouter le PDF puis la publier, le lien est déjà fait. Dans les formulaires TD et examen : liste « Cours lié ».
- **Design** : les zones cliquables se voient (titre en bleu, barre or + flèche sur les cartes, bouton secondaire contouré, icône par type : cours / TD / corrigé / examen) ; accueil refait (solde, niveau, série, 4 accès rapides) ; test de garde dans `core/tests.py`.

## Phase 6e — Filière, résumé, import multi-CSV, PDF après coup

- **Filière › Année › Matière** : nouveau modèle « Filière » (Médecine, Pharmacie…) ; une année appartient à une filière (« 3e année » peut exister dans deux filières). Gestion dans la page Catalogue et l'admin. `/apprendre/` affiche les filières, puis l'année, puis la matière ; chaque page montre son fil d'Ariane et le chemin complet (« Médecine › 3e année › Pharmaco ») apparaît sur les cartes et les pages de contenu. Une matière ne mélange pas les filières. La recherche et les filtres restent (`?tout=1`).
- **Page matière (leçons)** : chaque cours avec, dessous, son résumé, ses TD (avec nombre de corrigés) et ses examens ; les contenus sans cours viennent après.
- **Résumé** : nouveau type, lié à un cours (« l'essentiel pour réviser sans tout relire »), texte ou PDF, gratuit ou payant. Création : « Nouveau résumé » dans Mes contenus. CSV : `type=resume` + colonne `cours`.
- **CSV** : colonne `filiere` (obligatoire seulement si le même nom d'année existe dans plusieurs filières) ; **plusieurs CSV d'un coup** (les erreurs indiquent le fichier, un TD peut citer un cours d'un autre fichier) ; un `fichier` non fourni n'est plus une erreur : le nom est mémorisé (« PDF attendu »).
- **Ajouter les PDF après coup** : « À compléter » (un fichier par ligne) et « Déposer plusieurs PDF » (sans ZIP) : rattachement automatique par nom attendu puis par titre, vérification et confirmation avant écriture, conservation 24 h. Les contenus restent en brouillon jusqu'à publication.

## Production (plus tard, phase 7)

Variables d'environnement requises : `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL` ; facultatives : `CSRF_TRUSTED_ORIGINS`, `SITE_URL`. Commande de démarrage : `gunicorn config.wsgi`. Ne déploie pas avant la phase 7 (stockage privé persistant requis).

## Prochaine phase

Phase 5 : motivation (XP, niveaux, badges, séries, classement, recommandations).

## Phase 6f : validation des publications

- Nouveau statut « En attente de validation » (cours, TD, résumés, examens). Un contributeur **non de confiance** qui clique « Publier » envoie son élément à l'équipe ; il n'est visible des élèves qu'une fois validé.
- **Contributeur de confiance** : dans l'admin, « Contributeurs », cocher « De confiance » (ou action groupée « Marquer de confiance »). Ses publications sont directes. L'équipe (is_staff) publie toujours directement. Un profil inactif n'est jamais de confiance.
- **Tout valider d'un coup** : l'accueil (compte équipe) affiche « À valider : N », lien vers la liste filtrée ; sélectionner tout, action « Valider et publier la sélection ». Les éléments devenus invalides (PDF/question manquant) sont laissés en attente avec la raison. « Renvoyer en brouillon » ajoute un message visible par le contributeur.
- **Contributeur** : « Publier tous mes brouillons prêts (N) » sur Mes contenus et Mes examens ; case « Publier tout dès l'import » sur l'import CSV. Les éléments incomplets restent en brouillon.
- Limite connue : un élément déjà publié par un contributeur non de confiance peut encore être modifié sans nouvelle validation (à durcir si besoin).

### Habillage de l'administration (6f)
- Thème maison sans dépendance : `static/css/admin-decel.css` (couleurs, police et boutons DECEL, mode sombre), `templates/admin/base_site.html` et `templates/admin/index.html` (tableau de bord : éléments à valider, utilisateurs, lien « Confiance »).
- Accueil du site pour l'équipe : section « Administration » (à valider + lien vers l'admin). Sections de l'admin renommées en français.

## Phase 7a : SEO et mesure d'audience

**SEO**
- Chaque page publique a un titre et une description uniques, une URL canonique, un seul `h1` et des données structurées valides (fil d'Ariane, liste de leçons pour une matière, `LearningResource` pour un contenu, `Quiz` pour un examen, `FAQPage`, `WebSite`, `EducationalOrganization` pour l'accueil). Un test (`core/test_seo.py`) vérifie tout cela pour toutes les pages publiques.
- Pages ajoutées : `/comment-ca-marche/` (FAQ) et `/confidentialite/`. Les contenus ont un « Aperçu » public (~300 caractères) ; les examens affichent « Au programme » (chapitres).
- Sitemap : accueil, pages d'aide, filières, années et matières **qui ont du contenu publié**, contenus et examens publiés, avec date de modification. Les pages vides sont en `noindex`.
- Listes filtrées ou recherches : `noindex`. `robots.txt` bloque toutes les zones privées.
- À faire une fois en ligne : ajouter `SITE_URL` (domaine réel) dans l'environnement, déclarer le sitemap dans Google Search Console, vérifier l'indexation.

**Mesure d'audience (app `analytics`)**
- Pages vues, recherches, appareil, site d'origine, liens suivis (`?utm_source=whatsapp`). Aucune adresse IP ni cookie : empreinte de visiteur qui change chaque jour. « Ne pas me suivre » (DNT) et Global Privacy Control sont respectés. Robots, équipe et pages privées ne sont pas comptés. Désactivation totale : `ANALYTICS_ENABLED = False`.
- Tableau de bord : `/gestion/audience/` (équipe), export CSV, recherches sans résultat (contenus à créer).
- Suppression automatique : lancer chaque semaine `python manage.py purge_analytics` (13 mois).
- Pense à déclarer le traitement de données à l'autorité malienne de protection des données (APDP) avant le lancement public.

## Phase 7b : optimisation

Mesures faites avec 360 contenus : requêtes par page, poids des pages, temps de réponse.
- **Mes contenus** : 375 requêtes → quelques-unes (le calcul des gains se fait en une seule requête).
- **Page d'une matière** : 135 Ko pour 120 leçons → 20 leçons par page (pagination), moins de 60 Ko.
- **Compression** des pages HTML (GZip) : 3 à 4 fois moins de données sur réseau lent. **Sitemap** mis en cache 1 h.
- **Polices** préchargées (moins de scintillement au chargement). **Index** de base de données pour le parcours Filière > Année > Matière et pour « Mes contenus ».
- Garde-fous automatiques (`content/test_browse.py`, classe `PerformanceTests`) : le nombre de requêtes ne doit pas grandir avec le nombre de contenus.
- Déjà léger avant : CSS ~10 Ko compressé, polices WOFF2 en sous-ensemble latin, images compressées à l'envoi, PDF servis par l'application.
- À surveiller en production : `GZipMiddleware` suppose que le proxy ne recompresse pas ; ajouter un cache partagé (Redis) si plusieurs serveurs.

### Page d'accueil publique (7b)
Refonte : recherche dans l'en-tête, filières (liens vers les pages de parcours), derniers contenus et examens réels, chiffres réels (affichés seulement à partir de 10 contenus : jamais de chiffres inventés), « Comment ça marche », appel aux contributeurs, FAQ, appel final. Données de recherche déclarées pour Google (`SearchAction`). Tests dans `core/test_seo.py` (`HomePageTests`).

### Direction artistique (7b, version finale)
Bleu nuit conservé. Les accents viennent des tissus wax des photos : **cobalt** pour agir, **jaune soleil** réservé aux boutons sur fond sombre. Fond blanc légèrement bleuté (pas de crème), un seul rayon d'angle (12 px), aucune ombre. Titres en **Bricolage Grotesque** (licence libre OFL, hébergée localement), texte en Plus Jakarta Sans. Libellés en majuscules supprimés. Photos : bannière fondue dans le bleu nuit, cartes photo au même format et même traitement, bandeau final sur photo.
Photo de la bannière : `static/img/hero-student.webp`. Autres photos : `static/img/photos/`.

### Photos (7b)
Cinq photos dans `static/img/` (WebP, 20 à 70 Ko chacune) : bannière d'accueil (`hero-student.webp`), « Apprends en groupe », « Révise sans tout relire », « Choisis ta filière », appel final (`photos/`). Chargement différé sauf la bannière.
**Licences à vérifier avant le lancement public :** les noms de fichiers d'origine indiquent des banques d'images (Depositphotos : licence payante ; Freepik : gratuite avec mention de l'auteur, ou premium). Conserver les preuves d'achat ou de téléchargement, ajouter les mentions d'auteur exigées (par exemple dans la page « Confidentialité » ou un pied de page « Crédits photos »), ou remplacer par de vraies photos de la FMOS avec l'accord écrit des personnes.

## Phase 7c : Anciens sujets + pages intérieures

- Nouveau type de contenu « Ancien sujet » (`past_paper`) : gratuit (contrainte en base), classé par matière + année universitaire (`2023-2024`, validée) + session (1re / 2e).
- Titre généré automatiquement (« Matière, 2023-2024, 1re session ») ; publication refusée sans année ni session.
- Corrigés rattachables à un ancien sujet (comme à un TD). Pages : `/anciens-sujets/` et `/anciens-sujets/niveau/<id>-<slug>/` ; section aussi dans la page matière ; présent dans le sitemap.
- Bouton « Nouvel ancien sujet » dans l'espace contributeur. Import CSV des anciens sujets : à faire.
- Pubs : le module sponsor n'est pas encore construit ; les anciens sujets sont prévus avec pub, sans pub pour les abonnés.
- Design v8 : bandeau bleu nuit sur toutes les pages intérieures, cartes sans barre dorée.

## Phase 7d : messagerie, notifications, bandeau, design A4

- App `inbox`. **Messagerie** : chaque conversation est privée entre un utilisateur et l'équipe. L'utilisateur écrit depuis `/messages/` (5 nouvelles conversations par jour au maximum) et répond dans le fil. Pastille « non lu » (enveloppe) dans la barre du haut.
- **Côté admin** : liste Utilisateurs, cocher des personnes, action « Envoyer un message aux utilisateurs sélectionnés » (500 max par envoi, une conversation privée chacun). Menu « Conversations » : la réponse se tape sous l'historique. L'accueil de l'admin affiche le nombre de messages à répondre.
- **Notifications** (cloche) : message de l'équipe, paiement validé ou refusé, contenu publié ou renvoyé à revoir. Page `/notifications/`. Pas de notification poussée hors du site pour l'instant.
- **Bandeau d'information** : admin > « Annonces (bandeau) ». Texte, lien facultatif, style (information, bonne nouvelle, attention), public visé (tous, visiteurs, connectés, abonnés, non abonnés, contributeurs), dates, bouton fermer (mémorisé 90 jours par cookie, marche sans JavaScript).
- **Design A4** : une couleur par type de contenu (cours bleu, TD ambre, résumé violet, ancien sujet vert-bleu, examen orange, corrigé vert), variables `--kc`/`--kt` dans `static/css/decel.css` (bloc v10).
- Vidéos explicatives : prévu plus tard (aucun code ajouté).

## Phase 7e : vidéos YouTube

- Nouveau type de contenu « Vidéo » : le contributeur colle un lien YouTube (watch, youtu.be, shorts, embed acceptés) et peut indiquer le nom de la chaîne. On ne garde que l'identifiant : la vidéo reste chez YouTube, le créateur garde ses vues.
- Gratuite pour tous (la base l'impose) et visible sans connexion : la page est donc indexable, avec les données structurées `VideoObject` (Google peut l'afficher en résultat vidéo).
- Lecture : la miniature s'affiche, et le lecteur (domaine `youtube-nocookie.com`) ne se charge qu'au clic, ce qui économise les données de l'élève. Sans JavaScript, la miniature ouvre YouTube. Sous la vidéo : nom de la chaîne et lien « Voir sur YouTube ».
- Rattachement facultatif à un cours : la vidéo apparaît dans « Pour ce cours » (page matière) et « Vidéos du cours » (page du cours). Elle passe par la même validation que les autres contenus.
- Limites : il faut Internet pour voir la miniature et la vidéo (pas de lecture hors ligne) ; une vidéo dont le créateur a interdit l'intégration ne se lira pas dans le site (le lien YouTube reste disponible).

## Phase 7f : aide dans l'admin

- Chaque rubrique de l'admin affiche en une phrase à quoi elle sert (page d'accueil de l'admin et encadré « À quoi ça sert » en haut de chaque liste). Les textes sont dans `core/admin_help.py` ; un test vérifie qu'aucune rubrique n'est oubliée.
- Les noms anglais (completions, purchases…) sont passés en français.

## Phase 7h : bannières et bandeau d'installation

- **Cause des bannières invisibles** : le service worker (cache hors ligne) avait un nom de version fixe (`decel-v1`). Les téléphones gardaient donc d'anciens CSS/JS en cache et n'affichaient pas les nouveautés. La version est maintenant calculée automatiquement à partir des fichiers CSS/JS (`core/views.py: asset_version`) : chaque mise à jour renouvelle le cache toute seule.
- **Une seule fois** sur les téléphones déjà utilisés : recharger la page deux fois, ou « Effacer les données du site ».
- **Bandeau « Installer DECEL »** : intégré au site (pas une annonce admin). Il n'apparaît que si l'installation est possible, disparaît dès que l'appli est installée (ou ouverte en mode appli), peut être fermé (réapparaît après 14 jours). Sur iPhone il affiche l'astuce « Partager > Sur l'écran d'accueil ».
- **Annonces admin** : nouvelle case « Masquer pour ceux qui ont installé l'application » (utile pour une annonce du type « Installe l'appli »).

## Phase 7i : compression automatique des PDF

- À l'envoi d'un PDF (formulaire de contenu, ajout de fichier à un contenu en attente), le site réduit les images à ~150 DPI et les recompresse (`core/pdfopt.py`). Moteur : Ghostscript s'il est installé, sinon PyMuPDF (`pip install pymupdf`, dans requirements.txt).
- L'original est gardé si : fichier < 500 Ko, gain < 10 %, erreur, délai > 25 s, ou nombre de pages différent. Le contributeur ne voit jamais d'erreur.
- Réglages dans `config/settings/base.py` : `PDF_COMPRESS`, `PDF_MIN_SIZE_KB`, `PDF_MIN_GAIN_PERCENT`, `PDF_TIMEOUT_SECONDS`.
- Import en lot (ZIP+CSV) : pas de compression automatique (trop long dans une seule requête). Lancer ensuite :
  `python manage.py compress_pdfs --dry-run` (simulation), puis `python manage.py compress_pdfs` (ou `--limit 20`).
- Pour les PDF existants avant le déploiement : même commande. Relançable sans risque (l'ancien fichier n'est supprimé qu'après l'enregistrement du nouveau).
- Le script `compresser_pdf.py` (sur ton PC) reste utile pour compresser les 539 fichiers Telegram AVANT l'import.

## Phase 7j : exploitation (UptimeRobot, nettoyage, sauvegarde)

- **`/sante`** : répond « ok » (200) si le site et la base répondent, « erreur » (503) sinon. À donner à UptimeRobot (intervalle 5 min, type HTTP(s)). Il interroge la base : cela réveille Render et évite la mise en pause de Supabase. Non mesuré par les statistiques, interdit dans robots.txt.
- **`python manage.py maintenance`** : à lancer chaque semaine (Render « Cron Job » ou à la main). Supprime les sessions expirées, les pages vues/recherches de plus de 6 mois (avant : 13 mois), les notifications lues depuis plus de 90 jours.
- **Sauvegarde** : `tools/sauvegarde_db.sh` (pg_dump compressé, rotation des 8 dernières, restauration documentée dans l'en-tête, testée sur PostgreSQL 16). Automatique et gratuite via `.github/workflows/sauvegarde.yml` (chaque dimanche, secret `DATABASE_URL`, dépôt PRIVÉ obligatoire).

## Phase 7k : dépôt rapide de plusieurs PDF (`content/quick.py`)

- Page `/contributeur/depot-rapide/` (boutons dans « Mes contenus », l'accueil contributeur et « À compléter »).
- Étape 1 : choisir le type (cours, TD, résumé, ancien sujet), des réglages par défaut (niveau, matière, prix) et jusqu'à 40 fichiers.
- Étape 2 : DECEL devine d'après le nom du fichier : matière et niveau (mot entier, le nom le plus long l'emporte, « Bio » ne correspond pas à « Biologie »), année universitaire (`2023-2024`, `2023_2024`, `2023-24`), session (« rattrapage », « 2e session », « 1re session »), cours lié pour TD/résumé (titre du cours dans le nom). Un tableau permet de corriger ; matière inconnue = « À classer » (liste déroulante). Rien n'est créé avant la confirmation.
- Création en BROUILLON via le même formulaire que la création à la main (mêmes contrôles, compression PDF comprise). Les fichiers valides sont créés, ceux en erreur restent dans le tableau avec la raison.
- Différence avec « PDF en lot » (`attach.py`) : celui-ci rattache des fichiers à des contenus qui existent déjà.
- Tests : `content/test_quick.py` (13).

## Phase 8a : parcours Faculté › Classe › Matière › Chapitre
- « Filière » devient **Faculté** et « Année/Niveau » devient **Classe** partout à l'écran (les adresses web restent identiques pour le référencement). Le CSV accepte aussi les en-têtes `faculté` et `classe`.
- Un **chapitre** (`exams.Chapter`) appartient à une matière + une classe, avec un numéro facultatif. Page : `/apprendre/chapitre/<id>-<nom>/` = leçon(s), résumé, TD (+ corrigés), examens, vidéos. Les anciens sujets restent au niveau de la matière.
- Plusieurs professeurs, même chapitre : donner **exactement le même nom de chapitre** (la casse et « Chapitre 3 - » devant sont ignorés). Un doublon se corrige dans l'admin : cocher les chapitres › « Fusionner ».
- Formulaires : champ « Chapitre » avec suggestions ; vide pour un cours = titre du cours ; vide pour un TD/résumé/vidéo = chapitre du cours lié. Bouton « Ajouter à ce chapitre » (`?chapitre=`).
- Dépôt rapide : « chapitre 3 », « chap 3 », « ch3 » dans le nom du fichier est détecté. CSV : colonne `chapitre` valable pour cours, résumé, td, question.
- **Migration (une fois)** : chaque cours existant devient un chapitre (nom = titre du cours) ; ses TD, résumés, vidéos et examens y sont rattachés. Lancer `python manage.py migrate`.
- Sitemap : les chapitres publiés sont ajoutés. 428 tests.

## Phase 8b : look « nuit + or », bouton Ajouter, apparence modifiable
- Design « VIP premium » : sombre par défaut (bascule clair/sombre conservée, le clair devient ivoire + or). Les couleurs de type (cours, TD, résumé…) restent en petites touches.
- Contributeur : un seul bouton **Ajouter un contenu** (`/contributeur/ajouter/`) : 1) matière, classe, chapitre 2) ce qu'on ajoute. Le dernier chapitre est retenu et préremplit tous les formulaires. La page d'un chapitre affiche « Il manque : un TD, une vidéo » avec un bouton par manque.
- Admin › « Couleurs du site » (or, bleu nuit, fond sombre) et « Images de la page d'accueil » (5 emplacements, stockées en base en WebP, elles survivent aux redéploiements). Lancer `python manage.py migrate` (app `core`).
- 433 tests.

## Phase 8c : photos vers PDF, bandeaux gérables
- Formulaires de contenu (cours, résumé, TD, ancien sujet, corrigé) : champ **« Ou plusieurs photos »** (jusqu'à 30). Elles sont assemblées en un seul PDF léger, dans l'ordre choisi (`core/photos2pdf.py`).
- Il n'y a plus de bandeau automatique : tous les bandeaux se gèrent dans Admin › **Annonces (bandeau)** (case Actif, dates de début/fin, qui le voit, option « masquer si l'app est installée »).
- `python manage.py migrate` (inbox 0003). 438 tests.

## Phase 8d-1 : thèmes de couleurs (et outils de création visibles sur l’accueil contributeur)

- **Administration › Thèmes de couleurs** : chaque couleur du site (fonds, textes, boutons, accent, liens, messages, couleurs des types de contenu) se règle en **mode clair et en mode sombre**, avec aperçu en direct. Les combinaisons illisibles sont refusées. Action « Remettre les couleurs d'origine ».
- Le thème « du site » s'applique à tous. Les thèmes cochés « Proposé aux abonnés » (Océan et Forêt fournis) se choisissent dans **Accueil › Apparence**, avec une **couleur d'accent personnelle**. Réservé aux abonnés, contrôlé côté serveur à chaque page ; un abonnement expiré revient au thème du site.
- Les couleurs des types de contenu (cours, TD, résumé, ancien sujet, examen, corrigé, vidéo) viennent toujours du thème du site : modifiables par l'admin seulement.
- Mode clair/sombre : choix pour tous (sombre par défaut). Après `git pull` : `python manage.py migrate`.

### Page « Créer »
Nouvelle entrée **Créer** dans la barre du bas (visible seulement pour les contributeurs et l'admin) : Ajouter un contenu, Import CSV, PDF en lot, Dépôt rapide, À compléter (avec compteur), Mes contenus/examens/statistiques, Catalogue. L'accueil garde le bouton « Ajouter un contenu » et un lien vers cette page.

## Phase 8e : design de la vidéo + parcours
- **Plus aucun bandeau automatique** (installation, hors ligne) : tout se gère dans Admin › Annonces (bandeau). Après mise à jour : `python manage.py migrate`.
- **Coque « appli »** (`static/css/app.css`) : en-tête sobre avec logo en dégradé, barre du bas plate (Accueil, Apprendre, Examens ou Créer, Analyses, Moi), boutons en dégradé, cartes arrondies. Nouveau jeton de couleur « fin du dégradé » dans Admin › Thèmes de couleurs.
- **Bienvenue** (visiteur) : logo, deux boutons, le reste du texte SEO plus bas. **Inscription** : prénom/nom, e-mail, téléphone, mot de passe, faculté et classe en puces, code promo, conditions. **Accueil** : 4 tuiles colorées. **Apprendre** : faculté, classe et matières sur un seul écran. **Chapitre** : onglets colorés. **Moi** : portefeuille DC, code promo, messages, abonnement, apparence.

## Phase 8f : examens comme dans la vidéo
- Liste « S'entraîner » en lignes avec pastille QCM. Passage **une question à la fois** (barre de progression, Précédent/Suivant, « Remettre l'examen » à la dernière), options lettrées A, B, C… ; sans JavaScript, toutes les questions restent affichées. Sauvegarde automatique et minuteur inchangés.
- Résultat : anneau de score, verdict JUSTE/FAUX/PARTIEL par question, bonnes réponses en vert et erreurs en rouge, explications conservées.

## Phase 8g — « Reprendre » et données de test

- **Reprendre** : chaque fois qu'un élève connecté ouvre un chapitre qui a du contenu, il est mémorisé (`User.last_chapter`). L'accueil affiche alors une carte « Reprendre » qui y ramène. Migration `accounts/0005_last_chapter`.
- **Données de test** : `python manage.py seed_demo` crée facultés (Médecine, Pharmacie), classes, matières, chapitres, cours, résumés, TD (un payant à 20 DC), corrigés, anciens sujets et 10 examens QCM de 5 questions. Tout est préfixé « [TEST] ».
  - Comptes (mot de passe `Demo-pass-123`) : `demo-eleve@decel.test`, `demo-abonne@decel.test` (abonné actif), `demo-contrib@decel.test` (contributeur de confiance), `demo-admin@decel.test` (administrateur).
  - Relançable sans doublon. `--reset` supprime puis recrée les contenus et examens de test.
  - Sur un site en ligne (DEBUG désactivé), la commande exige `--force` (mots de passe connus de tous : à éviter en production).

## Phase 8h — Facultés et classes créées par les contributeurs

Les contributeurs créent facultés et classes depuis le Catalogue (déjà possible). Désormais visible : le menu Créer indique « Facultés, classes, matières, pays » et les formulaires de contenu proposent « + Ajouter une classe » et « + Ajouter une faculté », avec retour automatique au formulaire.

## Phase 8i — Aides « Comment faire »

Sur la page Créer, une section « Comment faire » : une aide par outil (ajouter un contenu, import CSV, PDF en lot, dépôt rapide, à compléter, catalogue), en étapes courtes lisibles sur téléphone. Chaque aide se modifie dans l'admin (« Aides Comment faire ») : texte, ordre, affichage, et un lien YouTube facultatif qui fait apparaître un bouton « Voir la vidéo » (seuls les liens YouTube sont acceptés). On ne voit que les aides des outils auxquels on a accès. Migration `core/0003_helpguide` (aides d'origine incluses).

## Phase 8j — Accueil public et « À réviser »

- **Accueil public** : retour du bandeau d'avant (photo, « Tes cours, tes TD, tes examens corrigés. Dans ta poche. », recherche, boutons d'inscription et de connexion, points forts), avec le nouveau look.
- **À réviser** (accueil connecté) : `engagement.services.chapters_to_review`, calcul par chapitre d'examen sur le dernier passage. Sous 60 % : « À renforcer » (refaire le QCM). Réussi : « À revoir » après 3 jours, puis 7, puis 14 selon le nombre de passages (répétition espacée). Les plus faibles d'abord, 3 au maximum. Rien à afficher = pas de bloc.
- `seed_demo` ajoute deux anciens passages à `demo-eleve` pour voir le bloc ; `--reset` les supprime aussi.

## Phase 8k — Cartes unies, plus de fonds pastel

Les tuiles de l'accueil, les pastilles d'icône, les pastilles de type et la carte « Reprendre » ont un fond bleu nuit uni (celui des cartes). La couleur du type n'apparaît plus que sur l'icône, le texte de la pastille et un fin liseré. Les boutons « Chapitre précédent / suivant » ne se chevauchent plus. Tout se règle par thème dans l'admin (couleurs de surface et de types).

## Phase 8l — Progression, défi du jour, parrainage et partage

- **Progression** (page résultat) : « 45 % → 70 %, +25 points » par rapport au passage précédent du même examen ; premier passage : invitation à revenir dans quelques jours.
- **Défi du jour** : passer un examen (copie non blanche) dans la journée donne 30 XP, une fois par jour. **Objectif de la semaine** : 3 examens, barre de progression sur l'accueil.
- **Parrainage** (page `/inviter/`, lien `/invitation/<code>/`) : le filleul s'inscrit par le lien. La prime n'est versée qu'au **premier vrai examen** du filleul (au moins 5 questions, copie non blanche) : 25 DC pour lui, 50 DC pour le parrain, jusqu'à 20 filleuls par parrain. Créer un compte ne rapporte rien (anti-faux comptes). Montants et plafond dans `core/rules.py` (`REFERRAL_REWARD_DC`, `REFERRED_REWARD_DC`, `REFERRAL_MAX_REWARDED`, `XP_DAILY_CHALLENGE`, `WEEKLY_GOAL_EXAMS`). Migration `accounts/0006_referral`.
- **Partage** : bouton « Partager mon résultat » (WhatsApp) sur la page résultat. Le lien `/partage/<jeton signé>/` est public, sans indexation, n'affiche que le prénom, la note, l'examen et la progression ; il a son image d'aperçu (1200×630, police Plus Jakarta Sans embarquée dans `engagement/fonts/`) générée à la demande. Ces pages sont exclues de robots.txt.

## Phase 8m — Anciens sujets, Progrès, Portefeuille

- **Anciens sujets** : niveaux en tuiles, derniers ajoutés en lignes ; page d'un niveau = matières, puis une ligne par sujet (année · session) et une ligne verte par corrigé.
- **Progrès** : carte de niveau avec barre de XP, trois chiffres (jours d'affilée, record, rang de la semaine), liens vers Analyses, Classement, Invitation et Statistiques, badges en grille de cartes unies (les verrouillés sont atténués sans transparence).
- **Portefeuille** : raccourcis « Gagner des DC » et « Code promo », historique avec pastille + (vert) ou pièce (orange) et montants colorés.

## Phase 8n — Mes analyses

Les graphiques utilisent maintenant les couleurs du thème (texte, grille, accent, orange pour les points faibles) : ils restent lisibles en mode sombre comme en mode clair. Chiffres clés en tuiles unies (3 + 2 sur téléphone), barres arrondies, noms de chapitres sans la matière (elle reste dans le tableau).

## Phase 8o — Accueil public sur ordinateur

Sur grand écran (≥ 900 px), l'accueil public n'est plus enfermé dans une colonne de téléphone : largeur 1160 px, grand bandeau (540 px de haut, titre plus grand), cartes photo en 4/3, sections (faculté, derniers contenus, étapes, questions) sur deux colonnes. Le téléphone ne change pas. Le fond de la page est aussi défini sur `html` (plus de flash blanc possible).

## Phase 8p — Couleurs libres

Plus aucune couleur n'est refusée. **Abonnés** : n'importe quelle couleur d'accent est acceptée ; elle sert telle quelle (boutons, repères) et les textes colorés en sont une version éclaircie ou assombrie automatiquement quand elle ressort peu sur le fond, pour que rien ne devienne illisible. Un message gentil prévient, sans bloquer. **Admin** : un thème avec des couleurs difficiles à lire est enregistré, avec un avertissement. Le contrôle de lisibilité (`core/themes.py`) reste utilisé pour prévenir, et la liste des thèmes d'origine reste lisible.

## Phase 8q — Admin au design DECEL « Nuit »
- static/css/admin-decel.css refait : fond bleu nuit, cartes pleines, une couleur par type, boutons 44 px, mobile.
- templates/admin/index.html : carte « À traiter aujourd'hui » + tuiles colorées, rubriques en grille.
- Aucune migration. Pensez à `collectstatic` au déploiement.

## API mobile (JSON)

Nouvelle application `api` : endpoints JSON sous `/api/` pour une application mobile, construits sur les services existants (examens, contenu, portefeuille, engagement). Aucune nouvelle dépendance : JSON pur Django, comme le reste du projet.

- **Connexion** : `POST /api/auth/connexion/` (e-mail + mot de passe) renvoie un jeton ; seul son hachage SHA-256 est stocké (`api/models.py`). `POST /api/auth/deconnexion/` révoque le jeton utilisé (un par appareil). `GET /api/auth/me/` : profil, progression, solde.
- **Lecture** (GET) : session web (PWA) ou en-tête `Authorization: Token <jeton>`. **Écriture** (POST) : jeton uniquement, jamais le cookie de session — aucune surface CSRF.
- **Catalogue et contenus** : `GET /api/catalogue/`, `GET /api/contenus/` (recherche, matière, type, gratuit, pagination), `GET /api/contenus/<id>/` (droits vérifiés par `content.services.can_access`, fichier servi par l'URL privée existante).
- **Examens** : `GET /api/examens/` et `/<id>/` (les bonnes réponses ne partent jamais), `POST /api/examens/<id>/demarrer/` (démarre ou reprend), `POST .../reponses/` (même contrat que l'autosave web), `POST .../remettre/` (notation, XP, badges et récompense via les services existants ; rejouable sans risque).
- **Progrès et portefeuille** : `GET /api/progres/` (XP, niveau, série, badges), `GET /api/classement/?periode=semaine|total`, `GET /api/portefeuille/` (solde + 20 dernières lignes du registre).
- **Erreurs** : JSON `{"erreur": "..."}` avec 401 (non authentifié), 403 (droits), 404, 409 (conflit métier : tentative terminée, temps écoulé…).
- **Tests** : 30 tests dédiés dans `api/tests.py` (505 au total, verts).

## API hors ligne (révision sans connexion, synchronisation)

Trois endpoints supplémentaires sous `/api/hors-ligne/`, pour réviser sans connexion puis rejouer les actions :

- **`GET /api/hors-ligne/paquet/`** : paquet à mettre en cache (filtre `?matiere=`, `?limite=`). Contenus accessibles avec leur texte et leur fichier (ceux payants non achetés n'embarquent que le résumé), et sujets d'examens sans les bonnes réponses.
- **`GET /api/hors-ligne/etat/`** : reprise après coupure — tentatives en cours avec les réponses déjà sauvegardées côté serveur, contenus terminés.
- **`POST /api/hors-ligne/synchroniser/`** (jeton) : rejoue les actions accumulées hors ligne — réponses et remise d'examens, « j'ai terminé » de contenus. Chaque entrée renvoie son propre statut ; **idempotent** : tout passe par les services existants (sauvegarde de réponse, remise rejouable, complétion `get_or_create`), donc rejouer une synchronisation ne paie pas deux fois d'XP ni de DC. La « limite connue » de la phase 4 est levée : la remise peut se faire hors ligne et être rejouée à la reconnexion.
- **Tests** : 13 tests dédiés dans `api/test_offline.py` (518 au total, verts).
