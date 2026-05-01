from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify, session
from flask_login import login_required, current_user
from datetime import datetime, timedelta, time
import random
from decimal import Decimal
from sqlalchemy import func, and_
from flask import current_app
from app import db
from app.models import User, Card, Transaction, Merchant, AbnormalTransaction, SystemLog, RechargeOrder, ConsumeLimit, TransactionConfirm
from app.routes.main import admin_required, merchant_required

transaction = Blueprint('transaction', __name__)

def generate_transaction_id():
    return f'T{datetime.now().strftime("%Y%m%d%H%M%S")}{random.randint(1000,9999)}'

def generate_order_no():
    return f'R{datetime.now().strftime("%Y%m%d%H%M%S")}{random.randint(1000,9999)}'

def generate_confirm_code():
    return ''.join(random.choices('0123456789', k=6))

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

def get_or_create_consume_limit(card):
    limit = ConsumeLimit.query.filter_by(card_id=card.id).first()
    if not limit:
        limit = ConsumeLimit(
            user_id=card.user_id,
            card_id=card.id,
            daily_limit=current_app.config.get('DEFAULT_DAILY_LIMIT', 500.00),
            single_limit=current_app.config.get('DEFAULT_SINGLE_LIMIT', 200.00),
            daily_count_limit=current_app.config.get('DEFAULT_DAILY_COUNT_LIMIT', 20),
            pin_required_amount=current_app.config.get('PIN_REQUIRED_AMOUNT', 50.00),
            require_pin=True,
            require_second_confirm=False,
            start_time=time(0, 0, 0),
            end_time=time(23, 59, 59),
            is_active=True
        )
        db.session.add(limit)
        db.session.commit()
    return limit

def check_consume_limits(card, amount):
    limit = get_or_create_consume_limit(card)
    
    if not limit.is_active:
        return True, None
    
    if float(amount) > float(limit.single_limit):
        return False, f'单笔消费金额超过限额（单笔限额：¥{limit.single_limit}）'
    
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = datetime.combine(today, datetime.max.time())
    
    today_amount = db.session.query(func.sum(Transaction.amount)).filter(
        Transaction.card_id == card.id,
        Transaction.type == 'consume',
        Transaction.created_at >= today_start,
        Transaction.created_at <= today_end
    ).scalar() or 0
    
    if float(today_amount) + float(amount) > float(limit.daily_limit):
        return False, f'今日消费金额已超过限额（日限额：¥{limit.daily_limit}，已消费：¥{"%.2f"|format(today_amount)}）'
    
    today_count = Transaction.query.filter(
        Transaction.card_id == card.id,
        Transaction.type == 'consume',
        Transaction.created_at >= today_start,
        Transaction.created_at <= today_end
    ).count()
    
    if today_count >= limit.daily_count_limit:
        return False, f'今日消费次数已超过限额（日次数限制：{limit.daily_count_limit}次）'
    
    now = datetime.utcnow().time()
    if limit.start_time and limit.end_time:
        if not (limit.start_time <= now <= limit.end_time):
            return False, f'当前时间不在允许消费时间段内（允许时间：{limit.start_time} - {limit.end_time}）'
    
    return True, None

def check_pin_required(card, amount):
    limit = get_or_create_consume_limit(card)
    
    if not limit.require_pin:
        return False
    
    if float(amount) >= float(limit.pin_required_amount):
        return True
    
    return False

def check_abnormal_transaction(trans, card):
    threshold = current_app.config.get('ABNORMAL_TRANSACTION_THRESHOLD', 500.0)
    count_threshold = current_app.config.get('ABNORMAL_TRANSACTION_COUNT', 3)
    interval_minutes = current_app.config.get('ABNORMAL_TRANSACTION_INTERVAL', 300) // 60
    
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
    
    if float(trans.amount) > float(card.balance) + float(trans.amount) * 0.3:
        is_abnormal = True
        abnormal_type = '大额异常' if not abnormal_type else abnormal_type + '、大额异常'
        description += f'交易金额占余额比例过高'
    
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

@transaction.route('/self-recharge', methods=['GET', 'POST'])
@login_required
def self_recharge():
    user_cards = Card.query.filter_by(
        user_id=current_user.id, 
        status='active', 
        is_lost=False
    ).all()
    
    if not user_cards:
        flash('您没有可用的一卡通卡片，请先联系管理员开卡', 'warning')
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        card_id = request.form.get('card_id', type=int)
        amount = request.form.get('amount', type=float)
        payment_method = request.form.get('payment_method', 'online')
        
        card = Card.query.get(card_id)
        if not card or card.user_id != current_user.id:
            flash('无效的卡片', 'danger')
            return redirect(url_for('transaction.self_recharge'))
        
        if not card.is_active():
            flash('卡片状态异常，无法充值', 'danger')
            return redirect(url_for('transaction.self_recharge'))
        
        min_amount = current_app.config.get('RECHARGE_MIN_AMOUNT', 1.0)
        max_amount = current_app.config.get('RECHARGE_MAX_AMOUNT', 5000.0)
        daily_limit = current_app.config.get('RECHARGE_DAILY_LIMIT', 10000.0)
        
        if amount < min_amount:
            flash(f'充值金额不能低于 {min_amount} 元', 'danger')
            return redirect(url_for('transaction.self_recharge'))
        
        if amount > max_amount:
            flash(f'单笔充值金额不能超过 {max_amount} 元', 'danger')
            return redirect(url_for('transaction.self_recharge'))
        
        if float(card.balance) + amount > current_app.config.get('CARD_MAX_BALANCE', 10000):
            flash('充值后余额超过最大限制（10000元）', 'danger')
            return redirect(url_for('transaction.self_recharge'))
        
        today = datetime.utcnow().date()
        today_start = datetime.combine(today, datetime.min.time())
        today_end = datetime.combine(today, datetime.max.time())
        
        today_recharge = db.session.query(func.sum(Transaction.amount)).filter(
            Transaction.card_id == card.id,
            Transaction.type == 'recharge',
            Transaction.created_at >= today_start,
            Transaction.created_at <= today_end
        ).scalar() or 0
        
        if float(today_recharge) + amount > daily_limit:
            flash(f'今日充值金额已超过限额（日限额：{daily_limit}元）', 'danger')
            return redirect(url_for('transaction.self_recharge'))
        
        order = RechargeOrder(
            order_no=generate_order_no(),
            user_id=current_user.id,
            card_id=card.id,
            amount=amount,
            payment_method=payment_method,
            status='pending'
        )
        
        db.session.add(order)
        db.session.commit()
        
        session['pending_recharge_order'] = order.id
        
        log_action('自助充值', f'创建充值订单：{order.order_no}，金额：{amount}元')
        
        return redirect(url_for('transaction.recharge_confirm', order_id=order.id))
    
    quick_amounts = [50, 100, 200, 500, 1000]
    payment_methods = current_app.config.get('PAYMENT_METHODS', {
        'alipay': '支付宝',
        'wechat': '微信支付',
        'bank': '银行卡',
        'online': '在线支付'
    })
    
    return render_template('transaction/self_recharge.html', 
                           cards=user_cards,
                           quick_amounts=quick_amounts,
                           payment_methods=payment_methods)

@transaction.route('/recharge-confirm/<int:order_id>', methods=['GET', 'POST'])
@login_required
def recharge_confirm(order_id):
    order = RechargeOrder.query.get_or_404(order_id)
    
    if order.user_id != current_user.id:
        flash('您没有权限查看此订单', 'danger')
        return redirect(url_for('transaction.self_recharge'))
    
    if order.status != 'pending':
        flash('该订单已处理', 'warning')
        return redirect(url_for('transaction.recharge_orders'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'confirm':
            card = Card.query.get(order.card_id)
            
            balance_before = float(card.balance)
            balance_after = balance_before + float(order.amount)
            
            trans = Transaction(
                transaction_id=generate_transaction_id(),
                card_id=card.id,
                user_id=card.user_id,
                type='recharge',
                amount=order.amount,
                balance_before=balance_before,
                balance_after=balance_after,
                description=f'自助充值（{order.payment_method}）',
                operator_id=current_user.id
            )
            
            card.balance = balance_after
            card.last_used = datetime.utcnow()
            
            order.status = 'success'
            order.payment_time = datetime.utcnow()
            order.transaction_id = trans.id
            
            db.session.add(trans)
            db.session.commit()
            
            log_action('自助充值', f'充值订单 {order.order_no} 支付成功，金额：{order.amount}元')
            flash(f'充值成功！金额：{order.amount}元，当前余额：{balance_after}元', 'success')
            
            return redirect(url_for('transaction.recharge_orders'))
        
        elif action == 'cancel':
            order.status = 'cancelled'
            order.fail_reason = '用户取消'
            db.session.commit()
            
            flash('订单已取消', 'info')
            return redirect(url_for('transaction.self_recharge'))
    
    payment_methods = current_app.config.get('PAYMENT_METHODS', {})
    
    return render_template('transaction/recharge_confirm.html', 
                           order=order,
                           card=order.card,
                           payment_method_name=payment_methods.get(order.payment_method, order.payment_method))

@transaction.route('/recharge-orders')
@login_required
def recharge_orders():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    status = request.args.get('status', '')
    
    query = RechargeOrder.query.filter_by(user_id=current_user.id)
    
    if status:
        query = query.filter_by(status=status)
    
    orders = query.order_by(RechargeOrder.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('transaction/recharge_orders.html', orders=orders, status=status)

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
        
        if float(card.balance) + amount > current_app.config.get('CARD_MAX_BALANCE', 10000):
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
        step = request.form.get('step', 'input')
        
        if step == 'input':
            card_number = request.form.get('card_number')
            amount = request.form.get('amount', type=float)
            pin = request.form.get('pin', '')
            description = request.form.get('description', '')
            
            card = Card.query.filter_by(card_number=card_number).first()
            if not card:
                flash('卡片不存在', 'danger')
                return redirect(url_for('transaction.consume'))
            
            if not card.is_active():
                flash('卡片状态异常，无法消费', 'danger')
                return redirect(url_for('transaction.consume'))
            
            if amount <= 0 or amount > current_app.config.get('TRANSACTION_MAX_AMOUNT', 5000):
                flash('消费金额无效（必须在0.01-5000元之间）', 'danger')
                return redirect(url_for('transaction.consume'))
            
            if float(card.balance) < amount:
                flash('余额不足', 'danger')
                return redirect(url_for('transaction.consume'))
            
            valid, msg = check_consume_limits(card, amount)
            if not valid:
                flash(msg, 'danger')
                return redirect(url_for('transaction.consume'))
            
            if check_pin_required(card, amount):
                if not card.pin_hash:
                    flash('该卡片未设置交易密码，请先通过自助服务设置密码', 'danger')
                    return redirect(url_for('transaction.consume'))
                
                if not card.check_pin(pin):
                    flash('交易密码错误', 'danger')
                    return redirect(url_for('transaction.consume'))
            
            limit = get_or_create_consume_limit(card)
            if limit.require_second_confirm:
                session['pending_consume'] = {
                    'card_number': card_number,
                    'amount': amount,
                    'pin': pin,
                    'description': description,
                    'card_id': card.id
                }
                
                code = generate_confirm_code()
                expire_time = datetime.utcnow() + timedelta(
                    minutes=current_app.config.get('CONFIRM_CODE_EXPIRE_MINUTES', 5)
                )
                
                session['confirm_code'] = code
                session['confirm_expire'] = expire_time.isoformat()
                
                if card.user and card.user.phone:
                    log_action('消费确认', f'发送确认码 {code} 到 {card.user.phone}')
                    flash(f'已发送确认码到您的手机，请输入验证码完成消费（测试码：{code}）', 'info')
                else:
                    flash(f'请输入确认码完成消费（测试码：{code}）', 'info')
                
                return render_template('transaction/consume_confirm.html', 
                                       card=card, 
                                       amount=amount,
                                       description=description)
            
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
        
        elif step == 'confirm':
            confirm_code = request.form.get('confirm_code')
            
            pending = session.get('pending_consume')
            if not pending:
                flash('消费会话已过期，请重新操作', 'danger')
                return redirect(url_for('transaction.consume'))
            
            stored_code = session.get('confirm_code')
            expire_str = session.get('confirm_expire')
            
            if not stored_code or not expire_str:
                flash('确认码已过期', 'danger')
                return redirect(url_for('transaction.consume'))
            
            expire_time = datetime.fromisoformat(expire_str)
            if datetime.utcnow() > expire_time:
                flash('确认码已过期', 'danger')
                session.pop('pending_consume', None)
                session.pop('confirm_code', None)
                session.pop('confirm_expire', None)
                return redirect(url_for('transaction.consume'))
            
            if confirm_code != stored_code:
                flash('确认码错误', 'danger')
                return render_template('transaction/consume_confirm.html',
                                       card=Card.query.get(pending['card_id']),
                                       amount=pending['amount'],
                                       description=pending.get('description', ''))
            
            card = Card.query.get(pending['card_id'])
            merchant = Merchant.query.filter_by(contact_person=current_user.name).first()
            
            amount = pending['amount']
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
                description=pending.get('description', '') or '消费',
                operator_id=current_user.id
            )
            
            card.balance = balance_after
            card.last_used = datetime.utcnow()
            
            db.session.add(trans)
            db.session.commit()
            
            check_abnormal_transaction(trans, card)
            
            session.pop('pending_consume', None)
            session.pop('confirm_code', None)
            session.pop('confirm_expire', None)
            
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

@transaction.route('/set-pin', methods=['GET', 'POST'])
@login_required
def set_pin():
    user_cards = Card.query.filter_by(
        user_id=current_user.id, 
        status='active', 
        is_lost=False
    ).all()
    
    if not user_cards:
        flash('您没有可用的一卡通卡片', 'warning')
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        card_id = request.form.get('card_id', type=int)
        current_pin = request.form.get('current_pin', '')
        new_pin = request.form.get('new_pin')
        confirm_pin = request.form.get('confirm_pin')
        
        card = Card.query.get(card_id)
        if not card or card.user_id != current_user.id:
            flash('无效的卡片', 'danger')
            return redirect(url_for('transaction.set_pin'))
        
        pin_length = current_app.config.get('PIN_LENGTH', 6)
        if len(new_pin) != pin_length or not new_pin.isdigit():
            flash(f'密码必须是 {pin_length} 位数字', 'danger')
            return redirect(url_for('transaction.set_pin'))
        
        if new_pin != confirm_pin:
            flash('两次输入的新密码不一致', 'danger')
            return redirect(url_for('transaction.set_pin'))
        
        if card.pin_hash:
            if not current_pin:
                flash('请输入当前密码', 'danger')
                return redirect(url_for('transaction.set_pin'))
            if not card.check_pin(current_pin):
                flash('当前密码错误', 'danger')
                return redirect(url_for('transaction.set_pin'))
        
        card.set_pin(new_pin)
        db.session.commit()
        
        log_action('设置PIN', f'卡片 {card.card_number} 设置/修改交易密码')
        flash('交易密码设置成功', 'success')
        
        return redirect(url_for('transaction.set_pin'))
    
    return render_template('transaction/set_pin.html', cards=user_cards)

@transaction.route('/consume-limits', methods=['GET', 'POST'])
@login_required
def consume_limits():
    user_cards = Card.query.filter_by(
        user_id=current_user.id, 
        status='active', 
        is_lost=False
    ).all()
    
    if not user_cards:
        flash('您没有可用的一卡通卡片', 'warning')
        return redirect(url_for('main.index'))
    
    card_id = request.args.get('card_id', type=int)
    if not card_id and user_cards:
        card_id = user_cards[0].id
    
    card = Card.query.get(card_id)
    if not card or card.user_id != current_user.id:
        card = user_cards[0] if user_cards else None
    
    if card:
        limit = get_or_create_consume_limit(card)
    else:
        limit = None
    
    if request.method == 'POST':
        if not card:
            flash('请先选择卡片', 'danger')
            return redirect(url_for('transaction.consume_limits'))
        
        limit = get_or_create_consume_limit(card)
        
        limit.daily_limit = request.form.get('daily_limit', type=float) or 500.0
        limit.single_limit = request.form.get('single_limit', type=float) or 200.0
        limit.daily_count_limit = request.form.get('daily_count_limit', type=int) or 20
        limit.pin_required_amount = request.form.get('pin_required_amount', type=float) or 50.0
        limit.require_pin = request.form.get('require_pin') == 'on'
        limit.require_second_confirm = request.form.get('require_second_confirm') == 'on'
        
        start_time_str = request.form.get('start_time', '00:00')
        end_time_str = request.form.get('end_time', '23:59')
        
        try:
            limit.start_time = datetime.strptime(start_time_str, '%H:%M').time()
            limit.end_time = datetime.strptime(end_time_str, '%H:%M').time()
        except:
            pass
        
        db.session.commit()
        
        log_action('修改限额', f'卡片 {card.card_number} 修改消费限额设置')
        flash('消费限额设置已更新', 'success')
        
        return redirect(url_for('transaction.consume_limits', card_id=card.id))
    
    return render_template('transaction/consume_limits.html', 
                           cards=user_cards,
                           current_card=card,
                           limit=limit)
