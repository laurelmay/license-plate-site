import datetime
import os
import sys

import sqlalchemy
from flask import Flask, request, render_template, send_from_directory, make_response
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Index
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from werkzeug.middleware.proxy_fix import ProxyFix


class BaseModel(DeclarativeBase):
    pass


db_string = os.getenv("DATABASE_URL")
if not db_string:
    print("DATABASE_URL must be specified", file=sys.stderr)
    sys.exit(1)

app = Flask(__name__)
app.wsgi_app = ProxyFix(
    app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1, x_prefix=1
)
app.config["SQLALCHEMY_DATABASE_URI"] = db_string
app.config["TEMPLATES_AUTO_RELOAD"] = True

db = SQLAlchemy(app, model_class=BaseModel)
TIME_BETWEEN_CLICKS = datetime.timedelta(hours=1)


class Visit(db.Model):
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True, autoincrement=True)
    ip_address: Mapped[str] = mapped_column(db.String)
    timestamp: Mapped[datetime.datetime] = mapped_column(db.DateTime(timezone=True))
    user_agent: Mapped[str] = mapped_column(db.String)


class RateLimit(db.Model):
    ip_address: Mapped[str] = mapped_column(db.String, primary_key=True)
    last_click: Mapped[datetime.datetime] = mapped_column(db.DateTime(timezone=True))

    __table_args__ = (Index("ip_address_last_click_idx", "ip_address", "last_click"),)


def can_click_by_ip(ip_address):
    now = datetime.datetime.now(tz=datetime.UTC)
    cutoff = now - TIME_BETWEEN_CLICKS

    updated = db.session.execute(
        sqlalchemy.update(RateLimit)
        .where(RateLimit.ip_address == ip_address, RateLimit.last_click < cutoff)
        .values(last_click=now)
    ).rowcount
    if updated:
        return True

    try:
        db.session.add(RateLimit(ip_address=ip_address, last_click=now))
        db.session.flush()
        return True
    except sqlalchemy.exc.IntegrityError:
        db.session.rollback()
        return False


def can_click_by_cookie(timestamp):
    if not timestamp:
        return True
    return datetime.datetime.fromisoformat(timestamp) <= datetime.datetime.now(tz=datetime.UTC)


@app.route("/")
def index():
    count = db.session.query(Visit).count()
    click_time = request.cookies.get("next_click")
    user_already_clicked = not can_click_by_cookie(click_time)
    return render_template("index.html", count=count, user_clicked=user_already_clicked)


@app.route("/count-me", methods=["POST"])
def count_me():
    timestamp = datetime.datetime.now(tz=datetime.UTC)
    ip_address = request.remote_addr
    user_agent = request.headers.get("User-Agent")
    fetch_mode = request.headers.get("Sec-Fetch-Site")
    if fetch_mode != "same-origin":
        app.logger.warning("Rejecting a cross-origin request [ip=%s]", ip_address)
        return "Cross-origin requests are not supported", 403
    try:
        if not can_click_by_ip(ip_address):
            app.logger.warning("Ignoring a duplicate request [ip=%s]", ip_address)
            return "Already clicked", 409
        db.session.add(
            Visit(ip_address=ip_address, timestamp=timestamp, user_agent=user_agent)
        )
        db.session.commit()
    except sqlalchemy.exc.IntegrityError as e:
        app.logger.error("Unable to record visit", exc_info=e)
        db.session.rollback()
        return "Bad request", 400

    resp = make_response("", 204)
    expires = timestamp + TIME_BETWEEN_CLICKS
    resp.set_cookie(
        "next_click",
        expires.isoformat(),
        max_age=3600,
        expires=expires,
        secure=True,
        httponly=True,
    )
    return resp


@app.route("/favicon.ico", methods=["GET"])
def favicon():
    return send_from_directory(
        os.path.join(app.root_path, "static"),
        "favicon.ico",
        mimetype="image/vnd.microsoft.icon",
    )


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
