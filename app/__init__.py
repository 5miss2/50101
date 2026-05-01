from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_migrate import Migrate
from datetime import datetime
from config import config

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()

def create_app(config_name='default'):
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    
    login_manager.login_view = 'auth.login'
    login_manager.login_message = '请先登录后再访问此页面'
    
    @app.context_processor
    def utility_processor():
        from app.models import AbnormalTransaction
        def current_time():
            return datetime.utcnow()
        
        def pending_abnormal_count():
            return AbnormalTransaction.query.filter_by(status='pending').count()
        
        return dict(
            current_time=current_time,
            pending_abnormal_count=pending_abnormal_count
        )
    
    from .routes.auth import auth as auth_blueprint
    app.register_blueprint(auth_blueprint, url_prefix='/auth')
    
    from .routes.card import card as card_blueprint
    app.register_blueprint(card_blueprint, url_prefix='/card')
    
    from .routes.transaction import transaction as transaction_blueprint
    app.register_blueprint(transaction_blueprint, url_prefix='/transaction')
    
    from .routes.access import access as access_blueprint
    app.register_blueprint(access_blueprint, url_prefix='/access')
    
    from .routes.merchant import merchant as merchant_blueprint
    app.register_blueprint(merchant_blueprint, url_prefix='/merchant')
    
    from .routes.stats import stats as stats_blueprint
    app.register_blueprint(stats_blueprint, url_prefix='/stats')
    
    from .routes.monitor import monitor as monitor_blueprint
    app.register_blueprint(monitor_blueprint, url_prefix='/monitor')
    
    from .routes.main import main as main_blueprint
    app.register_blueprint(main_blueprint)
    
    return app

from . import models
