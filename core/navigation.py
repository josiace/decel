"""Navigation principale : chaque phase du projet ajoute ses entrées ici.

Une entrée n'apparaît que si son URL existe : on peut donc livrer l'application
par morceaux sans casser la barre de navigation.
"""
NAV_ITEMS = [
    # (libellé, nom d'URL, icône, noms d'URL « dans cette section », [droit requis : 'creator'])
    ('Accueil', 'accounts:accueil', 'fa-home', ['accounts:accueil']),
    ('Apprendre', 'content:list', 'fa-book', ['content:list', 'content:detail', 'content:read', 'exams:list', 'exams:detail']),
    ('Créer', 'accounts:creer', 'fa-plus', ['accounts:creer', 'content:add', 'content:mine', 'content:todo', 'content:bulk', 'content:bulk_review', 'content:quick', 'content:quick_review', 'imports:upload', 'imports:confirm', 'exams:mine', 'catalog:catalogue'], 'creator'),
    ('Examens', 'exams:list', 'fa-clipboard-check', ['exams:list', 'exams:detail', 'exams:take', 'exams:result'], 'learner'),
    ('Analyses', 'engagement:progress', 'fa-chart-line', ['engagement:progress', 'engagement:leaderboard', 'insights:me', 'insights:contributor']),
    ('Moi', 'accounts:profile', 'fa-user', ['accounts:profile', 'accounts:appearance', 'wallet:home', 'billing:home', 'billing:new', 'billing:requests', 'promo:redeem']),
]
