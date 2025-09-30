from datetime import datetime, timedelta, timezone
import secrets
from flask import Flask, render_template, request, session, redirect, url_for
from bson.objectid import ObjectId
import redis
import pymongo

app = Flask(__name__)
app.config['SECRET_KEY'] = secrets.token_hex(16)
JST = timezone(timedelta(hours=9))

def create_mongodb_connection():
    user = '****'
    pwd = '****'
    client = pymongo.MongoClient('mongodb://' + user + ':' + pwd)
    db = client['****']
    return db

def create_redis_connection():
    conn = redis.Redis(host='localhost', port=****, db=****, password='****', decode_responses=True)
    return conn

@app.route("/")
def index():
    if 'user' not in session:
        return redirect(url_for('login'))

    db = create_mongodb_connection()
    conn = create_redis_connection()

    page = int(request.args.get('page', 1))
    per_page = 10
    skip = (page - 1) * per_page
    codes = list(db.code.find().sort("time", -1).skip(skip).limit(per_page))
    total_codes = db.code.count_documents({})
    total_pages = (total_codes + per_page - 1) // per_page

    fav_counts = {}

    for key in conn.scan_iter("code:fav:*"):
        code_id = key.split(":")[-1]
        count = conn.scard(key)
        if count > 0:
            fav_counts[code_id] = count

    fav_codes_all = []
    for code_id in fav_counts:
        code = db.code.find_one({"_id": ObjectId(code_id)})
        if code:
            code['fav_count'] = fav_counts[code_id]
            fav_codes_all.append(code)

    fav_codes_sorted = sorted(fav_codes_all, key=lambda x: x['fav_count'], reverse=True)

    fav_page = int(request.args.get('fav_page', 1))
    fav_per_page = 10
    fav_skip = (fav_page - 1) * fav_per_page
    fav_codes = fav_codes_sorted[fav_skip:fav_skip + fav_per_page]
    fav_total_pages = (len(fav_codes_sorted) + fav_per_page - 1) // fav_per_page

    return render_template(
        'index.html',
        codes=codes,
        page=page,
        total_pages=total_pages,
        fav_codes=fav_codes,
        fav_page=fav_page,
        fav_total_pages=fav_total_pages,
        user=session.get('user'),
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form['username']
        password = request.form['password']

        db = create_mongodb_connection()
        user = db.users.find_one({"username": username, "password": password})

        if user:
            session['user'] = username
            return redirect(url_for('index'))
        else:
            return render_template("login.html", error="ユーザ名またはパスワードが正しくありません")

    return render_template("login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form['username']
        password = request.form['password']

        db = create_mongodb_connection()
        if db.users.find_one({"username": username}):
            return render_template("register.html", error="そのユーザ名はすでに登録されています")

        db.users.insert_one({"username": username, "password": password})
        session['user'] = username
        return redirect(url_for('index'))

    return render_template("register.html")

@app.route("/logout")
def logout():
    session.pop('user', None)
    return redirect(url_for('login'))

@app.route("/mypage")
def mypage():
    if 'user' not in session:
        return redirect(url_for('login'))

    user = session['user']
    db = create_mongodb_connection()
    conn = create_redis_connection()

    codes = db.code.find({"author": session['user']})

    fav_codes_ids = []
    for key in conn.scan_iter("code:fav:*"):
        if conn.sismember(key, user):
            code_id = key.split(":")[-1]
            fav_codes_ids.append(code_id)

    from bson import ObjectId
    fav_codes = []
    for cid in fav_codes_ids:
        code = db.code.find_one({"_id": ObjectId(cid)})
        if code:
            fav_codes.append(code)

    return render_template(
        "mypage.html",
        codes=codes,
        fav_codes=fav_codes,
        user=user
    )


@app.route("/save", methods=["POST"])
def save():
    db = create_mongodb_connection()
    code_id = request.form.get('id')
    now = datetime.now(JST).strftime('%Y-%m-%d %H:%M:%S')

    if code_id:  # 編集
        db.code.update_one(
            {"_id": ObjectId(code_id)},
            {"$set": {
                "title": request.form['title'],
                "desc": request.form['desc'],
                "language": request.form['language'],
                "author": request.form['author'],
                "time": now,
                "program": request.form['program']
            }}
        )
    else:  # 新規作成
        db.code.insert_one({
            "title": request.form['title'],
            "desc": request.form['desc'],
            "language": request.form['language'],
            "author": request.form['author'],
            "time": now,
            "program": request.form['program']
        })
    
    return redirect(url_for('mypage'))



@app.route("/new_code", methods=["POST"])
def new_code():
    if 'user' not in session:
        return redirect(url_for('login'))

    title = request.form['title']
    desc = request.form['desc']
    language = request.form['language']
    author = session['user']
    time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    return render_template("edit_code.html",
                           title=title,
                           desc=desc,
                           language=language,
                           author=author,
                           time=time)

@app.route("/edit/<id>")
def edit(id):
    if 'user' not in session:
        return redirect(url_for('login'))

    db = create_mongodb_connection()
    code = db.code.find_one({"_id": ObjectId(id)})

    if not code:
        return "指定されたコードが見つかりません", 404

    if code['author'] != session['user']:
        return "他人のコードは編集できません", 403

    return render_template("edit_code.html",
                           title=code['title'],
                           desc=code['desc'],
                           language=code['language'],
                           author=code['author'],
                           time=code['time'],
                           program=code['program'],
                           id=id)

@app.route("/delete/<id>")
def delete(id):
    if 'user' not in session:
        return redirect(url_for('login'))

    db = create_mongodb_connection()
    code = db.code.find_one({"_id": ObjectId(id)})

    if not code:
        return "コードが見つかりません", 404

    if code['author'] != session['user']:
        return "他人のコードは削除できません", 403

    db.code.delete_one({"_id": ObjectId(id)})
    return redirect(url_for('mypage'))

@app.route('/search')
def search_code():
    query = request.args.get('query')
    if not query:
        return redirect(url_for('index'))

    db = create_mongodb_connection()
    regex = {'$regex': query, '$options': 'i'}
    results = db['code'].find({
        '$or': [
            {'author': regex},
            {'title': regex},
            {'desc': regex}
        ]
    })

    return render_template('search_results.html', codes=results, query=query)

@app.route('/detail/<id>')
def detail(id):
    db = create_mongodb_connection()
    code = db['code'].find_one({'_id': ObjectId(id)})
    if not code:
        return "コードが見つかりません", 404

    conn = create_redis_connection()
    fav_key = f'code:fav:{id}'
    user = session.get('user')

    is_favorited = conn.sismember(fav_key, user) if user else False
    favorite_count = conn.scard(fav_key)

    return render_template('detail.html', code=code, is_favorited=is_favorited, favorite_count=favorite_count)

@app.route("/favorite", methods=["POST"])
def favorite():
    if 'user' not in session:
        return redirect(url_for('login'))

    code_id = request.form['code_id']
    user = session['user']
    conn = create_redis_connection()

    voted_key = f'code:fav:{code_id}'
    has_favorited = conn.sismember(voted_key, user)

    if has_favorited:
        conn.srem(voted_key, user)
    else:
        conn.sadd(voted_key, user)

    return redirect(request.referrer or url_for('index'))

if __name__ == "__main__":
    app.run(debug=False, host='0.0.0.0', port=****)