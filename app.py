from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import os
import sqlite3
import hashlib
from datetime import datetime
import uuid

app = Flask(__name__)
CORS(app)  # Allow frontend to connect

# Configuration
UPLOAD_FOLDER = 'uploads'
DATABASE = 'filehost.db'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Initialize database
def init_db():
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    
    # Users table
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  username TEXT UNIQUE,
                  password TEXT,
                  name TEXT,
                  is_premium INTEGER DEFAULT 0,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    
    # Files table
    c.execute('''CREATE TABLE IF NOT EXISTS files
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER,
                  filename TEXT,
                  filepath TEXT,
                  filetype TEXT,
                  filesize INTEGER,
                  upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (user_id) REFERENCES users (id))''')
    
    # Create default test user
    c.execute("INSERT OR IGNORE INTO users (username, password, name) VALUES (?, ?, ?)",
              ('test', 'test', 'Test User'))
    c.execute("INSERT OR IGNORE INTO users (username, password, name, is_premium) VALUES (?, ?, ?, ?)",
              ('admin', 'admin123', 'Admin', 1))
    
    conn.commit()
    conn.close()

init_db()

# API Routes
@app.route('/')
def home():
    return "File Hosting API is running!"

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    username = data.get('username')
    password = data.get('password')
    
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    
    c.execute("SELECT id, username, name, is_premium FROM users WHERE username = ? AND password = ?",
              (username, password))
    user = c.fetchone()
    conn.close()
    
    if user:
        return jsonify({
            'success': True,
            'user': {
                'id': user[0],
                'username': user[1],
                'name': user[2],
                'isPremium': bool(user[3])
            }
        })
    else:
        return jsonify({'success': False, 'message': 'Invalid credentials'})

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    username = data.get('username')
    password = data.get('password')
    name = data.get('name', username)
    
    if not username or not password:
        return jsonify({'success': False, 'message': 'Username and password required'})
    
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    
    try:
        c.execute("INSERT INTO users (username, password, name) VALUES (?, ?, ?)",
                  (username, password, name))
        user_id = c.lastrowid
        conn.commit()
        
        return jsonify({
            'success': True,
            'user': {
                'id': user_id,
                'username': username,
                'name': name,
                'isPremium': False
            }
        })
    except sqlite3.IntegrityError:
        return jsonify({'success': False, 'message': 'Username already exists'})
    finally:
        conn.close()

@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'No file part'})
    
    file = request.files['file']
    user_id = request.form.get('user_id')
    
    if file.filename == '':
        return jsonify({'success': False, 'message': 'No selected file'})
    
    # Generate unique filename
    original_name = file.filename
    file_ext = os.path.splitext(original_name)[1]
    unique_name = f"{uuid.uuid4().hex}{file_ext}"
    filepath = os.path.join(UPLOAD_FOLDER, unique_name)
    
    # Save file
    file.save(filepath)
    filesize = os.path.getsize(filepath)
    
    # Determine file type
    if file_ext.lower() in ['.jpg', '.jpeg', '.png', '.gif', '.bmp']:
        filetype = 'image'
    elif file_ext.lower() in ['.pdf', '.doc', '.docx', '.txt', '.xls']:
        filetype = 'document'
    elif file_ext.lower() in ['.py', '.js', '.html', '.css', '.java']:
        filetype = 'code'
    elif file_ext.lower() in ['.zip', '.rar', '.7z', '.tar']:
        filetype = 'archive'
    else:
        filetype = 'other'
    
    # Save to database
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute('''INSERT INTO files (user_id, filename, filepath, filetype, filesize)
                 VALUES (?, ?, ?, ?, ?)''',
              (user_id, original_name, filepath, filetype, filesize))
    conn.commit()
    conn.close()
    
    return jsonify({
        'success': True,
        'message': 'File uploaded successfully',
        'file': {
            'name': original_name,
            'type': filetype,
            'size': filesize,
            'path': filepath
        }
    })

@app.route('/api/files/<int:user_id>')
def get_user_files(user_id):
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    
    c.execute('''SELECT id, filename, filetype, filesize, upload_date 
                 FROM files WHERE user_id = ? ORDER BY upload_date DESC''',
              (user_id,))
    
    files = []
    for row in c.fetchall():
        files.append({
            'id': row[0],
            'name': row[1],
            'type': row[2],
            'size': row[3],
            'date': row[4]
        })
    
    conn.close()
    return jsonify({'success': True, 'files': files})

@app.route('/api/download/<int:file_id>')
def download_file(file_id):
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    
    c.execute('SELECT filename, filepath FROM files WHERE id = ?', (file_id,))
    file_data = c.fetchone()
    conn.close()
    
    if file_data:
        filename, filepath = file_data
        return send_from_directory(
            directory=os.path.dirname(filepath),
            path=os.path.basename(filepath),
            as_attachment=True,
            download_name=filename
        )
    else:
        return jsonify({'success': False, 'message': 'File not found'})

@app.route('/api/delete/<int:file_id>', methods=['DELETE'])
def delete_file(file_id):
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    
    c.execute('SELECT filepath FROM files WHERE id = ?', (file_id,))
    file_data = c.fetchone()
    
    if file_data:
        filepath = file_data[0]
        
        # Delete from filesystem
        if os.path.exists(filepath):
            os.remove(filepath)
        
        # Delete from database
        c.execute('DELETE FROM files WHERE id = ?', (file_id,))
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'File deleted'})
    else:
        conn.close()
        return jsonify({'success': False, 'message': 'File not found'})

@app.route('/api/stats/<int:user_id>')
def get_user_stats(user_id):
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    
    # Get user info
    c.execute('SELECT username, name, is_premium FROM users WHERE id = ?', (user_id,))
    user = c.fetchone()
    
    # Get file stats
    c.execute('SELECT COUNT(*), SUM(filesize) FROM files WHERE user_id = ?', (user_id,))
    file_stats = c.fetchone()
    
    conn.close()
    
    if user:
        total_files = file_stats[0] or 0
        total_size = (file_stats[1] or 0) / (1024*1024)  # Convert to MB
        
        return jsonify({
            'success': True,
            'stats': {
                'username': user[0],
                'name': user[1],
                'isPremium': bool(user[2]),
                'totalFiles': total_files,
                'totalSize': round(total_size, 2),
                'uploadLimit': 50 if user[2] else 20
            }
        })
    else:
        return jsonify({'success': False, 'message': 'User not found'})

if __name__ == '__main__':
    app.run(debug=True, port=5000)