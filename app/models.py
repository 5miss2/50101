from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from app import db, login_manager

user_role = db.Table('user_role',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('role_id', db.Integer, db.ForeignKey('role.id'), primary_key=True)
)

class Role(db.Model):
    __tablename__ = 'role'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Role {self.name}>'

class User(UserMixin, db.Model):
    __tablename__ = 'user'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True)
    phone = db.Column(db.String(20))
    id_card = db.Column(db.String(50), unique=True)
    student_id = db.Column(db.String(50), unique=True)
    department = db.Column(db.String(100))
    user_type = db.Column(db.String(20), default='student')
    is_active = db.Column(db.Boolean, default=True)
    last_login = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    roles = db.relationship('Role', secondary=user_role, backref=db.backref('users', lazy='dynamic'))
    cards = db.relationship('Card', backref='user', lazy='dynamic')
    transactions = db.relationship('Transaction', backref='user', lazy='dynamic')
    access_logs = db.relationship('AccessLog', backref='user', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def has_role(self, role_name):
        return any(role.name == role_name for role in self.roles)
    
    def __repr__(self):
        return f'<User {self.username}>'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

class Card(db.Model):
    __tablename__ = 'card'
    
    id = db.Column(db.Integer, primary_key=True)
    card_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    card_physical_id = db.Column(db.String(50), unique=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    balance = db.Column(db.Numeric(10, 2), default=0.00)
    status = db.Column(db.String(20), default='active')
    card_type = db.Column(db.String(20), default='student')
    issue_date = db.Column(db.DateTime, default=datetime.utcnow)
    expiry_date = db.Column(db.DateTime)
    last_used = db.Column(db.DateTime)
    is_lost = db.Column(db.Boolean, default=False)
    lost_date = db.Column(db.DateTime)
    pin_hash = db.Column(db.String(256))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    transactions = db.relationship('Transaction', backref='card', lazy='dynamic')
    access_logs = db.relationship('AccessLog', backref='card', lazy='dynamic')
    access_authorizations = db.relationship('AccessAuthorization', backref='card', lazy='dynamic')
    
    def set_pin(self, pin):
        self.pin_hash = generate_password_hash(pin)
    
    def check_pin(self, pin):
        return check_password_hash(self.pin_hash, pin)
    
    def is_active(self):
        return self.status == 'active' and not self.is_lost
    
    def __repr__(self):
        return f'<Card {self.card_number}>'

class Merchant(db.Model):
    __tablename__ = 'merchant'
    
    id = db.Column(db.Integer, primary_key=True)
    merchant_code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    type = db.Column(db.String(50))
    contact_person = db.Column(db.String(50))
    phone = db.Column(db.String(20))
    email = db.Column(db.String(100))
    address = db.Column(db.String(200))
    status = db.Column(db.String(20), default='active')
    settlement_cycle = db.Column(db.String(20), default='daily')
    last_settlement_date = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    transactions = db.relationship('Transaction', backref='merchant', lazy='dynamic')
    settlements = db.relationship('MerchantSettlement', backref='merchant', lazy='dynamic')
    
    def __repr__(self):
        return f'<Merchant {self.name}>'

class Transaction(db.Model):
    __tablename__ = 'transaction'
    
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.String(50), unique=True, nullable=False, index=True)
    card_id = db.Column(db.Integer, db.ForeignKey('card.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    merchant_id = db.Column(db.Integer, db.ForeignKey('merchant.id'), index=True)
    type = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    balance_before = db.Column(db.Numeric(10, 2))
    balance_after = db.Column(db.Numeric(10, 2))
    status = db.Column(db.String(20), default='completed')
    description = db.Column(db.String(200))
    device_id = db.Column(db.String(50))
    location = db.Column(db.String(100))
    operator_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Transaction {self.transaction_id}>'

class AccessDoor(db.Model):
    __tablename__ = 'access_door'
    
    id = db.Column(db.Integer, primary_key=True)
    door_code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(200))
    building = db.Column(db.String(100))
    floor = db.Column(db.String(20))
    status = db.Column(db.String(20), default='active')
    device_info = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    access_logs = db.relationship('AccessLog', backref='door', lazy='dynamic')
    access_authorizations = db.relationship('AccessAuthorization', backref='door', lazy='dynamic')
    
    def __repr__(self):
        return f'<AccessDoor {self.name}>'

class AccessAuthorization(db.Model):
    __tablename__ = 'access_authorization'
    
    id = db.Column(db.Integer, primary_key=True)
    card_id = db.Column(db.Integer, db.ForeignKey('card.id'), nullable=False, index=True)
    door_id = db.Column(db.Integer, db.ForeignKey('access_door.id'), nullable=False, index=True)
    authorized_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    start_time = db.Column(db.DateTime, default=datetime.utcnow)
    end_time = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (db.UniqueConstraint('card_id', 'door_id', name='_card_door_uc'),)
    
    def __repr__(self):
        return f'<AccessAuthorization card:{self.card_id} door:{self.door_id}>'

class AccessLog(db.Model):
    __tablename__ = 'access_log'
    
    id = db.Column(db.Integer, primary_key=True)
    card_id = db.Column(db.Integer, db.ForeignKey('card.id'), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    door_id = db.Column(db.Integer, db.ForeignKey('access_door.id'), index=True)
    access_time = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    access_type = db.Column(db.String(20))
    status = db.Column(db.String(20), default='success')
    reason = db.Column(db.String(200))
    device_id = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<AccessLog {self.id}>'

class MerchantSettlement(db.Model):
    __tablename__ = 'merchant_settlement'
    
    id = db.Column(db.Integer, primary_key=True)
    settlement_id = db.Column(db.String(50), unique=True, nullable=False, index=True)
    merchant_id = db.Column(db.Integer, db.ForeignKey('merchant.id'), nullable=False, index=True)
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    total_transactions = db.Column(db.Integer, default=0)
    total_amount = db.Column(db.Numeric(10, 2), default=0.00)
    fee_amount = db.Column(db.Numeric(10, 2), default=0.00)
    net_amount = db.Column(db.Numeric(10, 2), default=0.00)
    status = db.Column(db.String(20), default='pending')
    processed_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    processed_at = db.Column(db.DateTime)
    remarks = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<MerchantSettlement {self.settlement_id}>'

class AbnormalTransaction(db.Model):
    __tablename__ = 'abnormal_transaction'
    
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id'), nullable=False, index=True)
    card_id = db.Column(db.Integer, db.ForeignKey('card.id'), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    abnormal_type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(500))
    risk_level = db.Column(db.String(20), default='medium')
    status = db.Column(db.String(20), default='pending')
    handled_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    handled_at = db.Column(db.DateTime)
    handling_notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<AbnormalTransaction {self.id}>'

class SystemLog(db.Model):
    __tablename__ = 'system_log'
    
    id = db.Column(db.Integer, primary_key=True)
    level = db.Column(db.String(20), default='info')
    module = db.Column(db.String(50))
    action = db.Column(db.String(100))
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    ip_address = db.Column(db.String(50))
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    
    def __repr__(self):
        return f'<SystemLog {self.id}>'
