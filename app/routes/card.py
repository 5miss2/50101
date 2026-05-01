from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta
import random
import string
from app import db
from app.models import User, Card, Transaction, AccessAuthorization, SystemLog
from app.routes.main import admin_required

card = Blueprint('card', __name__)

def generate_card_number():
    prefix = '6100'
    year = str(datetime.now().year)[2:]
    random_part = ''.join(random.choices(string.digits, k=8))
    return prefix + year + random_part

def log_action(action, details, level='info'):
    log = SystemLog(
        level=level,
        module='卡片管理',
        action=action,
        user_id=current_user.id,
        ip_address=request.remote_addr,
        details=details
    )
    db.session.add(log)
    db.session.commit()

@card.route('/list')
@login_required
def list_cards():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '')
    status = request.args.get('status', '')
    
    if current_user.has_role('admin'):
        query = Card.query
        if search:
            query = query.join(User).filter(
                Card.card_number.contains(search) |
                User.name.contains(search) |
                User.student_id.contains(search)
            )
        if status:
            query = query.filter(Card.status == status)
    else:
        query = Card.query.filter_by(user_id=current_user.id)
    
    cards = query.order_by(Card.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('card/list.html', cards=cards, search=search, status=status)

@card.route('/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create():
    if request.method == 'POST':
        user_id = request.form.get('user_id')
        card_type = request.form.get('card_type', 'student')
        initial_balance = request.form.get('initial_balance', 0, type=float)
        card_physical_id = request.form.get('card_physical_id')
        
        user = User.query.get_or_404(user_id)
        
        existing_active_card = Card.query.filter_by(
            user_id=user_id, status='active', is_lost=False
        ).first()
        if existing_active_card:
            flash(f'用户 {user.name} 已有激活的卡片', 'danger')
            return redirect(url_for('card.create'))
        
        card_number = generate_card_number()
        while Card.query.filter_by(card_number=card_number).first():
            card_number = generate_card_number()
        
        new_card = Card(
            card_number=card_number,
            card_physical_id=card_physical_id,
            user_id=user_id,
            balance=initial_balance,
            card_type=card_type,
            status='active'
        )
        
        if initial_balance > 0:
            from datetime import datetime
            transaction = Transaction(
                transaction_id=f'T{datetime.now().strftime("%Y%m%d%H%M%S")}{random.randint(1000,9999)}',
                card_id=new_card.id,
                user_id=user_id,
                type='recharge',
                amount=initial_balance,
                balance_before=0,
                balance_after=initial_balance,
                description='开卡初始充值',
                operator_id=current_user.id
            )
            db.session.add(transaction)
        
        db.session.add(new_card)
        db.session.commit()
        
        log_action('开卡发卡', f'为用户 {user.name} 创建卡片 {card_number}，初始余额：{initial_balance}')
        flash(f'卡片创建成功！卡号：{card_number}', 'success')
        
        return redirect(url_for('card.list'))
    
    users = User.query.filter_by(is_active=True).order_by(User.name).all()
    return render_template('card/create.html', users=users)

@card.route('/<int:card_id>')
@login_required
def detail(card_id):
    card = Card.query.get_or_404(card_id)
    
    if not current_user.has_role('admin') and card.user_id != current_user.id:
        flash('您没有权限查看此卡片', 'danger')
        return redirect(url_for('card.list'))
    
    page = request.args.get('page', 1, type=int)
    transactions = Transaction.query.filter_by(card_id=card_id).order_by(
        Transaction.created_at.desc()
    ).paginate(page=page, per_page=10, error_out=False)
    
    access_authorizations = AccessAuthorization.query.filter_by(
        card_id=card_id, is_active=True
    ).all()
    
    return render_template('card/detail.html', card=card, transactions=transactions, 
                           access_authorizations=access_authorizations)

@card.route('/<int:card_id>/report-lost', methods=['POST'])
@login_required
def report_lost(card_id):
    card = Card.query.get_or_404(card_id)
    
    if not current_user.has_role('admin') and card.user_id != current_user.id:
        flash('您没有权限操作此卡片', 'danger')
        return redirect(url_for('card.list'))
    
    if card.is_lost:
        flash('该卡片已挂失', 'warning')
        return redirect(url_for('card.detail', card_id=card_id))
    
    card.is_lost = True
    card.status = 'lost'
    card.lost_date = datetime.utcnow()
    
    db.session.commit()
    log_action('挂失', f'卡片 {card.card_number} 挂失成功')
    flash('卡片挂失成功', 'success')
    
    return redirect(url_for('card.detail', card_id=card_id))

@card.route('/<int:card_id>/cancel-lost', methods=['POST'])
@login_required
@admin_required
def cancel_lost(card_id):
    card = Card.query.get_or_404(card_id)
    
    if not card.is_lost:
        flash('该卡片未挂失', 'warning')
        return redirect(url_for('card.detail', card_id=card_id))
    
    card.is_lost = False
    card.status = 'active'
    
    db.session.commit()
    log_action('解挂', f'卡片 {card.card_number} 解挂成功')
    flash('卡片解挂成功', 'success')
    
    return redirect(url_for('card.detail', card_id=card_id))

@card.route('/<int:card_id>/reissue', methods=['GET', 'POST'])
@login_required
@admin_required
def reissue(card_id):
    old_card = Card.query.get_or_404(card_id)
    
    if request.method == 'POST':
        new_physical_id = request.form.get('new_physical_id')
        
        old_card.status = 'reissued'
        
        new_card_number = generate_card_number()
        while Card.query.filter_by(card_number=new_card_number).first():
            new_card_number = generate_card_number()
        
        new_card = Card(
            card_number=new_card_number,
            card_physical_id=new_physical_id,
            user_id=old_card.user_id,
            balance=old_card.balance,
            card_type=old_card.card_type,
            status='active'
        )
        
        old_authorizations = AccessAuthorization.query.filter_by(
            card_id=old_card.id, is_active=True
        ).all()
        for auth in old_authorizations:
            new_auth = AccessAuthorization(
                card_id=new_card.id,
                door_id=auth.door_id,
                authorized_by=current_user.id,
                start_time=datetime.utcnow(),
                is_active=True
            )
            db.session.add(new_auth)
        
        db.session.add(new_card)
        db.session.commit()
        
        log_action('补办', f'卡片 {old_card.card_number} 补办为新卡 {new_card_number}，余额转移：{old_card.balance}')
        flash(f'补办成功！新卡号：{new_card_number}，余额已转移', 'success')
        
        return redirect(url_for('card.detail', card_id=new_card.id))
    
    return render_template('card/reissue.html', card=old_card)

@card.route('/<int:card_id>/toggle-status', methods=['POST'])
@login_required
@admin_required
def toggle_status(card_id):
    card = Card.query.get_or_404(card_id)
    
    if card.status == 'active':
        card.status = 'frozen'
        action = '冻结'
    else:
        card.status = 'active'
        action = '解冻'
    
    db.session.commit()
    log_action(f'{action}卡片', f'卡片 {card.card_number} 已{action}')
    flash(f'卡片{action}成功', 'success')
    
    return redirect(url_for('card.detail', card_id=card_id))

@card.route('/api/search-user')
@login_required
@admin_required
def api_search_user():
    query = request.args.get('q', '')
    if not query:
        return jsonify([])
    
    users = User.query.filter(
        User.username.contains(query) |
        User.name.contains(query) |
        User.student_id.contains(query)
    ).limit(10).all()
    
    return jsonify([{
        'id': u.id,
        'name': u.name,
        'username': u.username,
        'student_id': u.student_id,
        'department': u.department
    } for u in users])
