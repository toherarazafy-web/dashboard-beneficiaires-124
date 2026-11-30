# Dashboard bénéficiaires & qualité des données

Application **Streamlit** prête à déposer dans GitHub pour analyser le classeur d’enregistrement des bénéficiaires / E‑Voucher.

## Fonctionnalités

- **Vue d’ensemble** : bénéficiaires, sexe, âge, taille des ménages, subventions et rythme de collecte.
- **Données** : filtres, recherche plein texte, sélection des champs et export CSV.
- **Qualité des données** : complétude, doublons, valeurs critiques manquantes, cohérence de la taille des ménages, âges, téléphones, dates et montants.
- **Bénéficiaires** : profil démographique et caractéristiques des ménages.
- **Géographie** : région, district, commune, fokontany, village et carte GPS lorsqu’elle est disponible.
- **E‑Voucher** : montants, saison, intervention, package et point de distribution.
- **Dictionnaire** : profil automatique des colonnes et exemples masqués.
- **Confidentialité** : les noms, téléphones, identifiants, photos et liens sont masqués par défaut.

## Démarrage local

```bash
git clone <URL_DU_DEPOT>
cd Dashboard_Beneficiaires_Streamlit
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

Ouvrez ensuite l’adresse affichée par Streamlit, généralement `http://localhost:8501`, puis chargez le fichier Excel depuis la barre latérale.

## Utiliser un fichier local automatiquement

Pour un usage local uniquement, vous pouvez créer le dossier `data` et y placer le classeur sous le nom :

```text
data/source.xlsx
```

Ce dossier est ignoré par Git afin d’éviter la publication accidentelle de données personnelles.

Vous pouvez aussi indiquer un autre chemin :

```bash
# macOS / Linux
DASHBOARD_DATA_PATH=/chemin/vers/fichier.xlsx streamlit run app.py

# PowerShell
$env:DASHBOARD_DATA_PATH="C:\chemin\vers\fichier.xlsx"
streamlit run app.py
```

## Publier dans GitHub

```bash
git init
git add .
git commit -m "Initialisation du dashboard Streamlit"
git branch -M main
git remote add origin <URL_DU_DEPOT_GITHUB>
git push -u origin main
```

## Déployer sur Streamlit Community Cloud

1. Connectez le dépôt GitHub à [Streamlit Community Cloud](https://share.streamlit.io/).
2. Sélectionnez la branche `main`.
3. Indiquez `app.py` comme fichier principal.
4. Déployez l’application.
5. Chargez le classeur depuis l’interface à chaque session.

## Protection des données

Le classeur source contient potentiellement des noms, numéros de téléphone, identifiants, CIN, photographies et liens privés. **Ne publiez pas le fichier source dans un dépôt GitHub public.** Le projet fourni n’inclut aucune donnée brute ; les motifs `.xlsx`, `.xls`, `.csv` et le dossier `data/` sont exclus par `.gitignore`.

Pour un déploiement avec conservation centralisée du fichier, utilisez un dépôt privé et un stockage sécurisé avec contrôle d’accès plutôt que d’ajouter le classeur directement au code source.

## Structure

```text
.
├── app.py
├── requirements.txt
├── runtime.txt
├── README.md
├── LICENSE
├── .gitignore
└── .streamlit/
    └── config.toml
```

## Adaptation du schéma

L’application reconnaît automatiquement les colonnes principales du classeur : dates, géographie, bénéficiaire, sexe, âge, taille du ménage, saison, package, subvention et métadonnées. Si certaines colonnes sont absentes, les visualisations correspondantes sont simplement masquées.
