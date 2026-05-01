from flask import Blueprint, render_template, redirect, url_for, request, flash, session
from flask_login import login_user, logout_user, login_required, current_user
from datetime import datetime
from app import db
from app.models import User, Role, SystemLog

auth = Blueprint('auth', __name__)

def log_system_action(module, action, details, level='info'):
    log = SystemLog(
        level=level,
        module=module,
        action=action,
        user_id=current_user.id if current_user.is_authenticated else None,
        ip_address=request.remote_addr,
        details=details
    )
    db.session.add(log)
    db.session.commit()

@auth.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        remember = request.form.get('remember') == 'on'
        
        if not username or not password:
            flash('请输入用户名和密码', 'danger')
            return render_template('auth/login.html')
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            if not user.is_active:
                flash('账户已被禁用，请联系管理员', 'danger')
                return render_template('auth/login.html')
            
            login_user(user, remember=remember)
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            log_system_action('认证', '登录', f'用户 {user.username} 登录成功')
            
            flash('登录成功！', 'success')
            
            next_page = request.args.get('next')
            if next_page:
                return redirect(next_page)
            return redirect(url_for('main.index'))
        else:
            log_system_action('认证', '登录失败', f'用户名 {username} 登录失败', level='warning')
            flash('用户名或密码错误', 'danger')
    
    return render_template('auth/login.html')

@auth.route('/logout')
@login_required
def logout():
    username = current_user.username
    logout_user()
    log_system_action('认证', '登出', f'用户 {username} 登出')
    flash('已安全退出', 'info')
    return redirect(url_for('auth.login'))

@auth.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        name = request.form.get('name')
        email = request.form.get('email')
        phone = request.form.get('phone')
        id_card = request.form.get('id_card')
        student_id = request.form.get('student_id')
        department = request.form.get('department')
        user_type = request.form.get('user_type', 'student')
        
        if User.query.filter_by(username=username).first():
            flash('用户名已存在', 'danger')
            return render_template('auth/register.html')
        
        if password != confirm_password:
            flash('两次密码输入不一致', 'danger')
            return render_template('auth/register.html')
        
        if email and User.query.filter_by(email=email).first():
            flash('邮箱已被注册', 'danger')
            return render_template('auth/register.html')
        
        if student_id and User.query.filter_by(student_id=student_id).first():
            flash('学号已被注册', 'danger')
            return render_template('auth/register.html')
        
        user = User(
            username=username,
            name=name,
            email=email,
            phone=phone,
            id_card=id_card,
            student_id=student_id,
            department=department,
            user_type=user_type,
            is_active=True
        )
        user.set_password(password)
        
        user_role = Role.query.filter_by(name='user').first()
        if user_role:
            user.roles.append(user_role)
        
        db.session.add(user)
        db.session.commit()
        
        log_system_action('认证', '注册', f'新用户 {username} 注册成功')
        flash('注册成功！请登录', 'success')
        return redirect(url_for('auth.login'))
    
    return render_template('auth/register.html')

@auth.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        phone = request.form.get('phone')
        
        if name:
            current_user.name = name
        if email:
            existing = User.query.filter(User.email == email, User.id != current_user.id).first()
            if existing:
                flash('邮箱已被使用', 'danger')
                return redirect(url_for('auth.profile'))
            current_user.email = email
        if phone:
            current_user.phone = phone
        
        db.session.commit()
        log_system_action('用户', '修改资料', f'用户 {current_user.username} 修改个人资料')
        flash('资料更新成功', 'success')
        return redirect(url_for('auth.profile'))
    
    return render_template('auth/profile.html', user=current_user)

@auth.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        old_password = request.form.get('old_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        
        if not current_user.check_password(old_password):
            flash('原密码错误', 'danger')
            return redirect(url_for('auth.change_password'))
        
        if new_password != confirm_password:
            flash('两次新密码输入不一致', 'danger')
            return redirect(url_for('auth.change_password'))
        
        current_user.set_password(new_password)
        db.session.commit()
        
        log_system_action('用户', '修改密码', f'用户 {current_user.username} 修改密码')
        flash('密码修改成功，请重新登录', 'success')
        return redirect(url_for('auth.logout'))
    
    return render_template('auth/change_password.html')
