import os
from dotenv import load_dotenv
load_dotenv()

import psycopg

from flask import Flask, render_template, request, redirect, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from db_postgres import connexion, init_db

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=True
)
init_db()


@app.route("/")
def accueil():
    return render_template("intro.html")


@app.route("/accueil")
def page_accueil():
    return render_template("index.html")

@app.route("/visiteur")
def visiteur():
    session["visiteur"] = True
    return redirect("/visiteur-espace")

@app.route("/visiteur-espace")
def visiteur_espace():
    if not session.get("visiteur"):
        return redirect("/")
    return render_template("visiteur.html")

@app.route("/inscription", methods=["GET", "POST"])
def inscription():
    if request.method == "POST":
        nom = request.form["nom"].strip()
        prenom = request.form["prenom"].strip()
        numero = request.form["numero"].strip()
        password = request.form["password"]

        if not numero or len(password) < 6:
            flash("Mot de passe : 6 caractères minimum.")
            return redirect("/inscription")

        conn = connexion()
        try:
            conn.execute(
                "INSERT INTO users (nom, prenom, numero, password) VALUES (%s, %s, %s, %s)",
                (nom, prenom, numero, generate_password_hash(password))
            )
            conn.commit()
        except psycopg.IntegrityError:
            conn.rollback()
            conn.close()
            flash("Ce numéro possède déjà un compte.")
            return redirect("/inscription")

        user = conn.execute(
            "SELECT id FROM users WHERE numero = %s", (numero,)
        ).fetchone()
        conn.close()

        session["user_id"] = user["id"]
        return redirect("/tableau")

    return render_template("inscription.html")


@app.route("/connexion", methods=["GET", "POST"])
def connexion_page():
    if request.method == "POST":
        numero = request.form["numero"].strip()
        password = request.form["password"]

        conn = connexion()
        user = conn.execute(
            "SELECT id, password FROM users WHERE numero = %s",
            (numero,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            return redirect("/tableau")

        flash("Numéro ou mot de passe incorrect.")
        return redirect("/connexion")

    return render_template("connexion.html")


@app.route("/tableau")
def tableau():
    if "user_id" not in session:
        return redirect("/connexion")

    conn = connexion()

    transactions = conn.execute(
        "SELECT * FROM transactions WHERE user_id = %s ORDER BY id DESC",
        (session["user_id"],)
    ).fetchall()

    solde = conn.execute("""
        SELECT COALESCE(SUM(
            CASE
                WHEN type = 'Dépôt' THEN montant
                WHEN type = 'Récupération' THEN -montant
                ELSE 0
            END
        ), 0) AS total
        FROM transactions WHERE user_id = %s
    """, (session["user_id"],)).fetchone()["total"]

    conn.close()
    return render_template(
        "tableau.html", solde=solde, transactions=transactions
    )


@app.route("/deposer", methods=["POST"])
def deposer():
    if "user_id" not in session:
        return redirect("/connexion")

    try:
        montant = int(request.form["montant"])
        if montant <= 0:
            raise ValueError
    except ValueError:
        flash("Montant invalide.")
        return redirect("/tableau")

    operateur = request.form["operateur"]
    conn = connexion()

    conn.execute(
        """INSERT INTO transactions
        (type, numero, montant, user_id, operateur, date)
        VALUES (%s, %s, %s, %s, %s, %s)""",
        (
            "Dépôt", "", montant, session["user_id"], operateur,
            datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        )
    )

    conn.commit()
    conn.close()
    flash("Dépôt effectué avec succès !")
    return redirect("/tableau")

@app.route("/recuperer", methods=["POST"])
def recuperer():
    if "user_id" not in session:
        return redirect("/connexion")

    try:
        montant = int(request.form["montant"])
        if montant <= 0:
            raise ValueError
    except ValueError:
        flash("Montant invalide.")
        return redirect("/tableau")

    operateur = request.form["operateur"]
    conn = connexion()

    solde = conn.execute("""
        SELECT COALESCE(SUM(
            CASE
                WHEN type = 'Dépôt' THEN montant
                WHEN type = 'Récupération' THEN -montant
                ELSE 0
            END
        ), 0) AS total
        FROM transactions WHERE user_id = %s
    """, (session["user_id"],)).fetchone()["total"]

    if montant > solde:
        conn.close()
        flash("Solde insuffisant.")
        return redirect("/tableau")

    conn.execute(
        """INSERT INTO transactions
        (type, numero, montant, user_id, operateur, date)
        VALUES (%s, %s, %s, %s, %s, %s)""",
        (
            "Récupération", "", montant, session["user_id"], operateur,
            datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        )
    )

    conn.commit()
    conn.close()
    flash("Récupération effectuée avec succès !")
    return redirect("/tableau")

@app.route("/deconnexion")
def deconnexion():
    session.clear()
    return redirect("/connexion")


@app.route("/profil")
def profil():
    if "user_id" not in session:
        return redirect("/connexion")

    conn = connexion()
    user = conn.execute(
        "SELECT * FROM users WHERE id = %s",
        (session["user_id"],)
    ).fetchone()
    conn.close()

    return render_template("profil.html", user=user)


@app.route("/mot-de-passe", methods=["GET", "POST"])
def mot_de_passe():
    if "user_id" not in session:
        return redirect("/connexion")

    if request.method == "POST":
        ancien = request.form["ancien"]
        nouveau = request.form["nouveau"]
        confirmation = request.form["confirmation"]

        conn = connexion()
        user = conn.execute(
            "SELECT * FROM users WHERE id = %s",
            (session["user_id"],)
        ).fetchone()

        if not user or not check_password_hash(user["password"], ancien):
            conn.close()
            flash("Ancien mot de passe incorrect.")
            return redirect("/mot-de-passe")

        if len(nouveau) < 6 or nouveau != confirmation:
            conn.close()
            flash("Les mots de passe ne correspondent pas.")
            return redirect("/mot-de-passe")

        conn.execute(
            "UPDATE users SET password = %s WHERE id = %s",
            (generate_password_hash(nouveau), session["user_id"])
        )

        conn.commit()
        conn.close()

        flash("Mot de passe modifié avec succès.")
        return redirect("/profil")

    return render_template("mot_de_passe.html")


@app.route("/admin/utilisateur/<int:user_id>")
def admin_utilisateur(user_id):
    if "user_id" not in session:
        return redirect("/connexion")

    conn = connexion()

    admin = conn.execute(
        "SELECT role FROM users WHERE id = %s",
        (session["user_id"],)
    ).fetchone()

    if not admin or admin["role"] != "admin":
        conn.close()
        return "Accès refusé", 403

    utilisateur = conn.execute(
        "SELECT id, numero FROM users WHERE id = %s",
        (user_id,)
    ).fetchone()

    if not utilisateur:
        conn.close()
        return "Utilisateur introuvable", 404

    historique = conn.execute(
        "SELECT * FROM transactions WHERE user_id = %s ORDER BY id DESC",
        (user_id,)
    ).fetchall()

    solde = conn.execute("""
        SELECT COALESCE(SUM(
            CASE
                WHEN type = 'Dépôt' THEN montant
                WHEN type = 'Récupération' THEN -montant
                ELSE 0
            END
        ), 0) AS total
        FROM transactions WHERE user_id = %s
    """, (user_id,)).fetchone()["total"]

    conn.close()

    return render_template(
        "admin_utilisateur.html",
        utilisateur=utilisateur,
        historique=historique,
        solde=solde
    )


@app.route("/admin")
def admin():
    if "user_id" not in session:
        return redirect("/connexion")

    conn = connexion()

    user = conn.execute(
        "SELECT role FROM users WHERE id = %s",
        (session["user_id"],)
    ).fetchone()

    if not user or user["role"] != "admin":
        conn.close()
        return "Accès refusé", 403

    total_users = conn.execute(
        "SELECT COUNT(*) AS total FROM users"
    ).fetchone()["total"]

    total_transactions = conn.execute(
        "SELECT COUNT(*) AS total FROM transactions"
    ).fetchone()["total"]

    historique = conn.execute("""
        SELECT t.*, u.numero AS numero_utilisateur
        FROM transactions t
        LEFT JOIN users u ON t.user_id = u.id
        ORDER BY t.id DESC
    """).fetchall()

    recherche = request.args.get("recherche", "").strip()

    users = conn.execute("""
        SELECT u.id, u.nom, u.prenom, u.numero,
        COALESCE((
            SELECT SUM(CASE
                WHEN t.type = 'Dépôt' THEN t.montant
                WHEN t.type = 'Récupération' THEN -t.montant
                ELSE 0
            END)
            FROM transactions t
            WHERE t.user_id = u.id
        ), 0) AS solde
        FROM users u
        WHERE u.numero LIKE %s
        ORDER BY u.id DESC
    """, (f"%{recherche}%",)).fetchall()

    conn.close()

    return render_template(
        "admin.html",
        total_users=total_users,
        total_transactions=total_transactions,
        users=users,
        historique=historique
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
