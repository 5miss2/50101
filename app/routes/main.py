from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from sqlalchemy import func, and_
from app import db
from app.models import User, Card, Transaction, Merchant, AccessLog, AbnormalTransaction, SystemLog

main = Blueprint('main', __name__)

def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.has_role('admin'):
            flash('您没有权限访问此页面', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function

def merchant_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('请先登录', 'danger')
            return redirect(url_for('auth.login'))
        if not (current_user.has_role('admin') or current_user.has_role('merchant')):
            flash('您没有权限访问此页面', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function

@main.route('/')
@login_required
def index():
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = datetime.combine(today, datetime.max.time())
    
    stats = {
        'total_users': User.query.count(),
        'total_cards': Card.query.filter_by(status='active').count(),
        'total_merchants': Merchant.query.filter_by(status='active').count(),
        'today_transactions': Transaction.query.filter(
            Transaction.created_at >= today_start,
            Transaction.created_at <= today_end
        ).count(),
    }
    
    if current_user.has_role('admin'):
        today_amount = db.session.query(func.sum(Transaction.amount)).filter(
            Transaction.type == 'consume',
            Transaction.created_at >= today_start,
            Transaction.created_at <= today_end
        ).scalar() or 0
        
        stats['today_amount'] = float(today_amount)
        stats['pending_abnormal'] = AbnormalTransaction.query.filter_by(status='pending').count()
        
        recent_transactions = Transaction.query.order_by(Transaction.created_at.desc()).limit(10).all()
        
        return render_template('admin/dashboard.html', stats=stats, recent_transactions=recent_transactions)
    
    elif current_user.has_role('merchant'):
        merchant = Merchant.query.filter_by(contact_person=current_user.name).first()
        if merchant:
            merchant_stats = {
                'today_transactions': Transaction.query.filter(
                    Transaction.merchant_id == merchant.id,
                    Transaction.created_at >= today_start,
                    Transaction.created_at <= today_end
                ).count(),
                'today_amount': db.session.query(func.sum(Transaction.amount)).filter(
                    Transaction.merchant_id == merchant.id,
                    Transaction.type == 'consume',
                    Transaction.created_at >= today_start,
                    Transaction.created_at <= today_end
                ).scalar() or 0,
            }
            stats.update(merchant_stats)
        
        return render_template('merchant/dashboard.html', stats=stats)
    
    else:
        user_cards = Card.query.filter_by(user_id=current_user.id, status='active').all()
        user_stats = {
            'my_cards': len(user_cards),
            'total_balance': sum(float(card.balance) for card in user_cards),
            'recent_transactions': Transaction.query.filter_by(
                user_id=current_user.id
            ).order_by(Transaction.created_at.desc()).limit(5).all(),
        }
        stats.update(user_stats)
        
        return render_template('user/dashboard.html', stats=stats, cards=user_cards)

@main.route('/system-logs')
@login_required
@admin_required
def system_logs():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    
    logs = SystemLog.query.order_by(SystemLog.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('admin/system_logs.html', logs=logs)

@main.route('/users')
@login_required
@admin_required
def users():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '')
    
    query = User.query
    if search:
        query = query.filter(
            User.username.contains(search) |
            User.name.contains(search) |
            User.student_id.contains(search) |
            User.phone.contains(search)
        )
    
    users = query.order_by(User.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('admin/users.html', users=users, search=search)

@main.route('/user/<int:user_id>/toggle-status')
@login_required
@admin_required
def toggle_user_status(user_id):
    user = User.query.get_or_404(user_id)
    user.is_active = not user.is_active
    db.session.commit()
    
    status = '启用' if user.is_active else '禁用'
    flash(f'用户 {user.username} 已{status}', 'success')
    
    return redirect(url_for('main.users'))

@main.route('/user/<int:user_id>/assign-role', methods=['POST'])
@login_required
@admin_required
def assign_role(user_id):
    user = User.query.get_or_404(user_id)
    role_name = request.form.get('role')
    
    role = Role.query.filter_by(name=role_name).first()
    if role and role not in user.roles:
        user.roles.append(role)
        db.session.commit()
        flash(f'已为用户 {user.username} 分配角色：{role_name}', 'success')
    else:
        flash('角色分配失败', 'danger')
    
    return redirect(url_for('main.users'))
