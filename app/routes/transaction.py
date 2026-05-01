from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta
import random
from decimal import Decimal
from sqlalchemy import func, and_
from app import db
from app.models import User, Card, Transaction, Merchant, AbnormalTransaction, SystemLog
from app.routes.main import admin_required, merchant_required

transaction = Blueprint('transaction', __name__)

def generate_transaction_id():
    return f'T{datetime.now().strftime("%Y%m%d%H%M%S")}{random.randint(1000,9999)}'

def log_action(action, details, level='info'):
    log = SystemLog(
        level=level,
        module='交易管理',
        action=action,
        user_id=current_user.id,
        ip_address=request.remote_addr,
        details=details
    )
    db.session.add(log)
    db.session.commit()

def check_abnormal_transaction(trans, card):
    threshold = 500.0
    count_threshold = 3
    interval_minutes = 5
    
    is_abnormal = False
    abnormal_type = None
    description = ''
    
    if float(trans.amount) > threshold:
        is_abnormal = True
        abnormal_type = '大额交易'
        description = f'交易金额 {trans.amount} 超过阈值 {threshold}'
    
    time_start = trans.created_at - timedelta(minutes=interval_minutes)
    recent_trans = Transaction.query.filter(
        Transaction.card_id == card.id,
        Transaction.id != trans.id,
        Transaction.created_at >= time_start,
        Transaction.type == 'consume'
    ).count()
    
    if recent_trans >= count_threshold:
        is_abnormal = True
        abnormal_type = '频繁交易' if not abnormal_type else abnormal_type + '、频繁交易'
        description += f'{interval_minutes}分钟内交易 {recent_trans} 次，超过阈值 {count_threshold}'
    
    if is_abnormal:
        abnormal = AbnormalTransaction(
            transaction_id=trans.id,
            card_id=card.id,
            user_id=card.user_id,
            abnormal_type=abnormal_type,
            description=description,
            risk_level='high' if '大额' in abnormal_type else 'medium',
            status='pending'
        )
        db.session.add(abnormal)
        db.session.commit()
        log_action('异常交易检测', f'检测到异常交易：{trans.transaction_id}，类型：{abnormal_type}', level='warning')
    
    return is_abnormal

@transaction.route('/list')
@login_required
def list_transactions():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '')
    trans_type = request.args.get('type', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')
    
    query = Transaction.query
    
    if current_user.has_role('admin'):
        if search:
            query = query.join(Card).join(User).filter(
                Transaction.transaction_id.contains(search) |
                Card.card_number.contains(search) |
                User.name.contains(search)
            )
    elif current_user.has_role('merchant'):
        merchant = Merchant.query.filter_by(contact_person=current_user.name).first()
        if merchant:
            query = query.filter_by(merchant_id=merchant.id)
    else:
        query = query.filter_by(user_id=current_user.id)
        if search:
            query = query.join(Card).filter(
                Transaction.transaction_id.contains(search) |
                Card.card_number.contains(search)
            )
    
    if trans_type:
        query = query.filter(Transaction.type == trans_type)
    
    if start_date:
        try:
            start = datetime.strptime(start_date, '%Y-%m-%d')
            query = query.filter(Transaction.created_at >= start)
        except:
            pass
    
    if end_date:
        try:
            end = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
            query = query.filter(Transaction.created_at < end)
        except:
            pass
    
    transactions = query.order_by(Transaction.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('transaction/list.html', transactions=transactions, 
                           search=search, trans_type=trans_type, start_date=start_date, end_date=end_date)

@transaction.route('/recharge', methods=['GET', 'POST'])
@login_required
@admin_required
def recharge():
    if request.method == 'POST':
        card_id = request.form.get('card_id')
        amount = request.form.get('amount', type=float)
        payment_method = request.form.get('payment_method', 'cash')
        description = request.form.get('description', '')
        
        card = Card.query.get_or_404(card_id)
        
        if not card.is_active():
            flash('卡片状态异常，无法充值', 'danger')
            return redirect(url_for('transaction.recharge'))
        
        if amount <= 0:
            flash('充值金额必须大于0', 'danger')
            return redirect(url_for('transaction.recharge'))
        
        if float(card.balance) + amount > 10000:
            flash('充值后余额超过最大限制（10000元）', 'danger')
            return redirect(url_for('transaction.recharge'))
        
        balance_before = float(card.balance)
        balance_after = balance_before + amount
        
        trans = Transaction(
            transaction_id=generate_transaction_id(),
            card_id=card.id,
            user_id=card.user_id,
            type='recharge',
            amount=amount,
            balance_before=balance_before,
            balance_after=balance_after,
            description=description or f'{payment_method}充值',
            operator_id=current_user.id
        )
        
        card.balance = balance_after
        card.last_used = datetime.utcnow()
        
        db.session.add(trans)
        db.session.commit()
        
        log_action('充值', f'卡片 {card.card_number} 充值 {amount} 元，余额：{balance_after}')
        flash(f'充值成功！卡号：{card.card_number}，金额：{amount}元', 'success')
        
        return redirect(url_for('transaction.recharge'))
    
    cards = Card.query.filter_by(status='active', is_lost=False).order_by(Card.created_at.desc()).all()
    return render_template('transaction/recharge.html', cards=cards)

@transaction.route('/consume', methods=['GET', 'POST'])
@login_required
@merchant_required
def consume():
    if request.method == 'POST':
        card_number = request.form.get('card_number')
        amount = request.form.get('amount', type=float)
        pin = request.form.get('pin')
        description = request.form.get('description', '')
        
        card = Card.query.filter_by(card_number=card_number).first()
        if not card:
            flash('卡片不存在', 'danger')
            return redirect(url_for('transaction.consume'))
        
        if not card.is_active():
            flash('卡片状态异常，无法消费', 'danger')
            return redirect(url_for('transaction.consume'))
        
        if amount <= 0 or amount > 5000:
            flash('消费金额无效（必须在0.01-5000元之间）', 'danger')
            return redirect(url_for('transaction.consume'))
        
        if float(card.balance) < amount:
            flash('余额不足', 'danger')
            return redirect(url_for('transaction.consume'))
        
        if card.pin_hash and not card.check_pin(pin):
            flash('密码错误', 'danger')
            return redirect(url_for('transaction.consume'))
        
        merchant = Merchant.query.filter_by(contact_person=current_user.name).first()
        
        balance_before = float(card.balance)
        balance_after = balance_before - amount
        
        trans = Transaction(
            transaction_id=generate_transaction_id(),
            card_id=card.id,
            user_id=card.user_id,
            merchant_id=merchant.id if merchant else None,
            type='consume',
            amount=amount,
            balance_before=balance_before,
            balance_after=balance_after,
            description=description or '消费',
            operator_id=current_user.id
        )
        
        card.balance = balance_after
        card.last_used = datetime.utcnow()
        
        db.session.add(trans)
        db.session.commit()
        
        check_abnormal_transaction(trans, card)
        
        log_action('消费', f'卡片 {card.card_number} 消费 {amount} 元，余额：{balance_after}')
        flash(f'消费成功！金额：{amount}元，剩余余额：{balance_after}元', 'success')
        
        return redirect(url_for('transaction.consume'))
    
    merchants = Merchant.query.filter_by(status='active').all()
    return render_template('transaction/consume.html', merchants=merchants)

@transaction.route('/<int:trans_id>')
@login_required
def detail(trans_id):
    trans = Transaction.query.get_or_404(trans_id)
    
    if not current_user.has_role('admin'):
        if current_user.has_role('merchant'):
            merchant = Merchant.query.filter_by(contact_person=current_user.name).first()
            if merchant and trans.merchant_id != merchant.id:
                flash('您没有权限查看此交易', 'danger')
                return redirect(url_for('transaction.list'))
        elif trans.user_id != current_user.id:
            flash('您没有权限查看此交易', 'danger')
            return redirect(url_for('transaction.list'))
    
    return render_template('transaction/detail.html', transaction=trans)

@transaction.route('/refund/<int:trans_id>', methods=['POST'])
@login_required
@admin_required
def refund(trans_id):
    trans = Transaction.query.get_or_404(trans_id)
    
    if trans.type != 'consume':
        flash('只能对消费交易进行退款', 'danger')
        return redirect(url_for('transaction.detail', trans_id=trans_id))
    
    if trans.status == 'refunded':
        flash('该交易已退款', 'warning')
        return redirect(url_for('transaction.detail', trans_id=trans_id))
    
    card = Card.query.get(trans.card_id)
    if not card:
        flash('关联卡片不存在', 'danger')
        return redirect(url_for('transaction.detail', trans_id=trans_id))
    
    refund_amount = float(trans.amount)
    balance_before = float(card.balance)
    balance_after = balance_before + refund_amount
    
    refund_trans = Transaction(
        transaction_id=generate_transaction_id(),
        card_id=card.id,
        user_id=card.user_id,
        merchant_id=trans.merchant_id,
        type='refund',
        amount=refund_amount,
        balance_before=balance_before,
        balance_after=balance_after,
        description=f'退款：原交易号 {trans.transaction_id}',
        operator_id=current_user.id
    )
    
    trans.status = 'refunded'
    card.balance = balance_after
    
    db.session.add(refund_trans)
    db.session.commit()
    
    log_action('退款', f'交易 {trans.transaction_id} 退款 {refund_amount} 元')
    flash(f'退款成功！金额：{refund_amount}元', 'success')
    
    return redirect(url_for('transaction.detail', trans_id=trans_id))
