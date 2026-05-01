import os
from app import create_app, db
from app.models import User, Role, Card, Merchant, AccessDoor

app = create_app(os.getenv('FLASK_CONFIG') or 'default')

@app.shell_context_processor
def make_shell_context():
    return dict(db=db, User=User, Role=Role, Card=Card, 
                Merchant=Merchant, AccessDoor=AccessDoor)

@app.cli.command()
def init_db():
    db.create_all()
    print('数据库初始化完成!')
    
@app.cli.command()
def create_admin():
    from werkzeug.security import generate_password_hash
    from app.models import User, Role
    
    admin_role = Role.query.filter_by(name='admin').first()
    if not admin_role:
        admin_role = Role(name='admin', description='系统管理员')
        db.session.add(admin_role)
    
    user_role = Role.query.filter_by(name='user').first()
    if not user_role:
        user_role = Role(name='user', description='普通用户')
        db.session.add(user_role)
    
    merchant_role = Role.query.filter_by(name='merchant').first()
    if not merchant_role:
        merchant_role = Role(name='merchant', description='商户用户')
        db.session.add(merchant_role)
    
    db.session.commit()
    
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(
            username='admin',
            password_hash=generate_password_hash('admin123'),
            name='系统管理员',
            email='admin@campus.edu',
            phone='13800138000',
            is_active=True
        )
        admin.roles.append(admin_role)
        db.session.add(admin)
        db.session.commit()
        print('管理员账户创建完成! 用户名: admin, 密码: admin123')
    else:
        print('管理员账户已存在!')

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
