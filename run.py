import os
from backend.app import app

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=int(os.environ.get('PORT',8000)), debug=False)
