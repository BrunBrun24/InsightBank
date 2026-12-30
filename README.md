# InsightBank

Application de bureau pour suivre ses comptes, ses placements en bourse et son patrimoine. Tout reste sur votre ordinateur.

![Accueil, avec des données fictives](docs/accueil.png)

![Graphiques de la banque, avec des données fictives](docs/banque.png)

## Ce qu'elle fait

- **Banque** : relevés BNP Paribas (CSV, Excel, OFX), OFX des autres banques ou modèle Excel, classement par catégorie, recherche et filtres, modification ou suppression par lot, graphiques interactifs.
- **Bourse** : fichiers Trade Republic (compte-titres et PEA), OFX des autres courtiers ou modèle Excel, achats, ventes et dividendes, performance comparée à un indice, analyse titre par titre.
- **Patrimoine** : tous les comptes et placements réunis, dans la devise de votre choix.
- **Rapports** : bilans en page web interactive, à ouvrir sans connexion, ou en classeur Excel.

## Lancer l'application

Sous Windows, avec [Python](https://www.python.org/downloads/) 3.11 ou plus, double-cliquez sur `lancer.bat`. Le premier lancement installe ce qu'il faut et demande une connexion Internet.

Ou à la main :

```bash
pip install -r requirements.txt
python src/main.py
```

La fenêtre utilise Microsoft Edge WebView2, déjà présent dans Windows 11 et dans la plupart des Windows 10.

## Créer l'exécutable

Double-cliquez sur `construire_exe.bat`. Le résultat est `dist\InsightBank.exe`.

## Reprendre les données d'une version précédente

Copiez le dossier `data`, le fichier `config.json` et, s'il existe, `mot-de-passe.json` de l'ancienne version à côté de `lancer.bat`, ou à côté de `InsightBank.exe` si vous utilisez l'exécutable. Gardez l'ancien dossier tant que vous n'avez pas vérifié vos chiffres.

Vous n'avez qu'une sauvegarde `.json` ou `.zip` ? Ouvrez Réglages, puis Restaurer.

Au premier lancement, les bases sont mises à jour. Une copie d'avant la mise à jour est gardée dans `data/sauvegardes`. Certains chiffres de bourse changent, parce que des calculs ont été corrigés : voir [CHANGELOG.md](CHANGELOG.md).

## Où sont vos données

| Emplacement | Contenu |
| --- | --- |
| `data/` | Comptes, opérations, catégories, justificatifs |
| `config.json` | Réglages |
| `mot-de-passe.json` | Serrure des données chiffrées, si vous avez un mot de passe. Il n'y est pas lisible. À copier avec `data` |
| `erreurs.log` | Détail technique des erreurs |

Ces fichiers sont à côté de l'application, ou dans `%LOCALAPPDATA%\InsightBank` si son dossier est protégé en écriture. Git les ignore.

## Sauvegardes et mot de passe

Dans Réglages :

- **Mot de passe** : demandé à chaque ouverture. Il chiffre les bases du dossier `data` et les sauvegardes.
- **Sauvegarde automatique** : une par semaine, dans le dossier de votre choix (OneDrive, disque externe…). Elle se fait quand l'application est ouverte. Un mot de passe est obligatoire.
- **Sauvegarder** : une sauvegarde tout de suite, où vous voulez.
- **Restaurer** : accepte les fichiers `.zip` et les anciens `.json`.

**Mot de passe oublié : les données et les sauvegardes sont perdues.** Il n'existe aucun moyen de les ouvrir sans lui. Notez-le ailleurs que sur cet ordinateur.

Une sauvegarde garde le mot de passe du jour où elle a été faite. Si vous en changez, notez aussi l'ancien. Pour regarder dans une sauvegarde sans InsightBank, utilisez 7-Zip : l'Explorateur Windows ne sait pas extraire ces fichiers (erreur 0x80004005).

Ne sont pas chiffrés : `config.json` (réglages, règles de classement, noms des derniers bilans), les bilans que vous téléchargez, et les fichiers que vous rangez vous-même dans `data`, comme les relevés de votre banque.

## Confidentialité

Vos opérations et vos montants ne quittent pas votre ordinateur. L'application ne se connecte qu'à Yahoo Finance, pour les cours de bourse et les taux de change : elle lui envoie alors le code des titres et des devises, jamais vos quantités ni vos montants.

## Développer

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
python outils/demo.py demo              # crée des données fictives dans demo/
python outils/serveur_dev.py demo       # ouvre l'interface dans un navigateur
```

| Dossier | Rôle |
| --- | --- |
| `src/accounts` | Données, imports et calculs |
| `src/api.py` | Tout ce que l'interface peut demander à Python |
| `src/web` | L'interface, en HTML, CSS et JavaScript, sans étape de construction |
| `tests` | Tests automatiques |

## Licence

Le code est sous licence MIT. La police Bricolage Grotesque est sous licence OFL (`src/web/fonts/OFL.txt`).

> **Highcharts** n'est pas sous licence MIT et reste la propriété de son éditeur. Si vous réutilisez ou redistribuez ce projet, y compris l'exécutable, vous devez respecter la [licence Highcharts](https://www.highcharts.com/license) : usage personnel non commercial, ou licence commerciale.
