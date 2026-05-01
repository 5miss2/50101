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
    
    RECHARGE_MIN_AMOUNT = 1.0
    RECHARGE_MAX_AMOUNT = 5000.0
    RECHARGE_DAILY_LIMIT = 10000.0
    
    DEFAULT_DAILY_LIMIT = 500.0
    DEFAULT_SINGLE_LIMIT = 200.0
    DEFAULT_DAILY_COUNT_LIMIT = 20
    PIN_REQUIRED_AMOUNT = 50.0
    
    CONFIRM_CODE_EXPIRE_MINUTES = 5
    PIN_LENGTH = 6
    
    PAYMENT_METHODS = {
        'alipay': '支付宝',
        'wechat': '微信支付',
        'bank': '银行卡',
        'cash': '现金',
        'online': '在线支付'
    }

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
