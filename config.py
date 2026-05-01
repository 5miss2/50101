import os
from datetime import timedelta

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'campus-card-secret-key-2024'
    
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'mysql+pymysql://root:password@localhost/campus_card'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = True
    
    PERMANENT_SESSION_LIFETIME = timedelta(hours=2)
    
    UPLOAD_FOLDER = 'uploads'
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    
    CARD_INITIAL_BALANCE = 0.0
    CARD_MAX_BALANCE = 10000.0
    TRANSACTION_MIN_AMOUNT = 0.01
    TRANSACTION_MAX_AMOUNT = 5000.0
    
    ABNORMAL_TRANSACTION_THRESHOLD = 500.0
    ABNORMAL_TRANSACTION_COUNT = 3
    ABNORMAL_TRANSACTION_INTERVAL = 300

class DevelopmentConfig(Config):
    DEBUG = True
    
class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    
class ProductionConfig(Config):
    DEBUG = False
    SQLALCHEMY_ECHO = False

config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
