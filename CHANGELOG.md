# Journal des versions

## 2.0.0 (30 décembre 2026)

### Nouvelle interface

- Menu en haut, toujours visible : Accueil, Banque, Bourse, Patrimoine, Rapports, Comptes et Réglages. La fenêtre s'ouvre agrandie.
- Les graphiques interactifs sont dans l'application, plus seulement dans les rapports. Chacun peut passer en plein écran.
- Opérations groupées par jour, avec recherche, filtres, modification, suppression par lot et annulation.
- Pages pour gérer les catégories, le classement automatique, les comptes et les placements.
- Accueil : la carte Patrimoine montre sa courbe et sa progression depuis janvier, en montant et en %.
- Catégories et sous-catégories rangées par ordre alphabétique dans toutes les listes.
- Bourse : valeur, plus-value et dividendes par titre, pour les positions ouvertes, vendues ou toutes.
- 49 devises, dont le dong vietnamien. Seuls les taux des devises utilisées sont téléchargés. Une devise sans taux de change connu est refusée, plutôt que comptée comme des euros.

### Imports

- On dépose directement les fichiers : la banque ou le courtier est reconnu au contenu, ainsi que le compte.
- Formats : BNP Paribas en CSV, Excel ou OFX ; Trade Republic en CSV ; toute autre banque ou tout autre courtier en OFX. Pour le reste, un modèle Excel à remplir.
- Trade Republic : le compte-titres et le PEA d'un même fichier sont séparés. Cadeaux, corrections de dividendes, titres reçus ou retirés sont pris en compte.
- Chaque ligne se coche, et sa catégorie se corrige avant l'enregistrement. Une ligne illisible n'empêche plus d'importer les autres.
- Le motif caché dans les virements (Wero, SEPA…) devient le libellé, et la personne va dans le commentaire.
- Les doublons sont reconnus entre un fichier CSV et un fichier OFX. Une opération supprimée à la main ne revient pas.
- Les commerçants courants sont classés automatiquement, et signalés avant l'import.

### Rapports

- Le bilan de toutes les années, puis chaque année. L'application demande où enregistrer et n'en garde pas de copie. Les 10 derniers sont listés.

### Mot de passe et sauvegardes

- Mot de passe facultatif, demandé à chaque ouverture. Il chiffre (AES-256) les bases de `data`, leurs copies et les sauvegardes. Oublié, il rend les données illisibles.
- Sauvegarde automatique : une par semaine, dans le dossier choisi, les 10 plus récentes étant gardées. Elle demande un mot de passe.
- Les sauvegardes sont des fichiers `.zip`, bien plus petits, avec les catégories et les réglages. Les anciennes `.json` se restaurent toujours.

### Calculs corrigés

Ces corrections peuvent changer des chiffres que vous connaissiez.

- Gain d'une vente partielle : il était faux.
- Frais d'achat : ils étaient mal retirés de l'argent disponible, et comptés deux fois pour Trade Republic.
- Performance en % : l'argent d'une vente réinvesti comptait comme un nouvel apport, ce qui la sous-estimait.
- Volatilité : les week-ends étaient comptés comme des jours de bourse, ce qui la sous-estimait.
- Patrimoine : l'argent non investi des placements est maintenant compté.
- Retraits Trade Republic : ils étaient ignorés.
- Remboursements : ils viennent en déduction de la dépense dans le bilan Excel.
- Importer deux fois le même fichier ne double plus les opérations.

### Données

- Les bases d'une version précédente sont copiées dans `data/sauvegardes` avant leur mise à jour.
- `lancer.bat` réinstalle les bibliothèques quand leur liste change.
