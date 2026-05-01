from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from sqlalchemy import func, and_
from app import db
from app.models import Merchant, Transaction, MerchantSettlement, SystemLog, User
from app.routes.main import admin_required, merchant_required

merchant = Blueprint('merchant', __name__)

def log_action(action, details, level='info'):
    log = SystemLog(
        level=level,
        module='商户管理',
        action=action,
        user_id=current_user.id,
        ip_address=request.remote_addr,
        details=details
    )
    db.session.add(log)
    db.session.commit()

def generate_settlement_id():
    return f'S{datetime.now().strftime("%Y%m%d%H%M%S")}'

@merchant.route('/list')
@login_required
@admin_required
def list_merchants():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '')
    status = request.args.get('status', '')
    
    query = Merchant.query
    if search:
        query = query.filter(
            Merchant.name.contains(search) |
            Merchant.merchant_code.contains(search) |
            Merchant.contact_person.contains(search)
        )
    if status:
        query = query.filter(Merchant.status == status)
    
    merchants = query.order_by(Merchant.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('merchant/list.html', merchants=merchants, search=search, status=status)

@merchant.route('/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create():
    if request.method == 'POST':
        merchant_code = request.form.get('merchant_code')
        name = request.form.get('name')
        type = request.form.get('type')
        contact_person = request.form.get('contact_person')
        phone = request.form.get('phone')
        email = request.form.get('email')
        address = request.form.get('address')
        settlement_cycle = request.form.get('settlement_cycle', 'daily')
        
        if Merchant.query.filter_by(merchant_code=merchant_code).first():
            flash('商户编号已存在', 'danger')
            return redirect(url_for('merchant.create'))
        
        new_merchant = Merchant(
            merchant_code=merchant_code,
            name=name,
            type=type,
            contact_person=contact_person,
            phone=phone,
            email=email,
            address=address,
            settlement_cycle=settlement_cycle,
            status='active'
        )
        
        db.session.add(new_merchant)
        db.session.commit()
        
        log_action('创建商户', f'创建商户：{name}，编号：{merchant_code}')
        flash('商户创建成功', 'success')
        
        return redirect(url_for('merchant.list_merchants'))
    
    return render_template('merchant/form.html', merchant=None)

@merchant.route('/<int:merchant_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit(merchant_id):
    merchant_obj = Merchant.query.get_or_404(merchant_id)
    
    if request.method == 'POST':
        merchant_obj.name = request.form.get('name')
        merchant_obj.type = request.form.get('type')
        merchant_obj.contact_person = request.form.get('contact_person')
        merchant_obj.phone = request.form.get('phone')
        merchant_obj.email = request.form.get('email')
        merchant_obj.address = request.form.get('address')
        merchant_obj.settlement_cycle = request.form.get('settlement_cycle', 'daily')
        merchant_obj.status = request.form.get('status', 'active')
        
        db.session.commit()
        log_action('编辑商户', f'编辑商户：{merchant_obj.name}')
        flash('商户信息更新成功', 'success')
        
        return redirect(url_for('merchant.list_merchants'))
    
    return render_template('merchant/form.html', merchant=merchant_obj)

@merchant.route('/<int:merchant_id>')
@login_required
def detail(merchant_id):
    merchant_obj = Merchant.query.get_or_404(merchant_id)
    
    if not current_user.has_role('admin'):
        if merchant_obj.contact_person != current_user.name:
            flash('您没有权限查看此商户', 'danger')
            return redirect(url_for('main.index'))
    
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = datetime.combine(today, datetime.max.time())
    
    today_stats = {
        'trans_count': Transaction.query.filter(
            Transaction.merchant_id == merchant_id,
            Transaction.type == 'consume',
            Transaction.created_at >= today_start,
            Transaction.created_at <= today_end
        ).count(),
        'trans_amount': db.session.query(func.sum(Transaction.amount)).filter(
            Transaction.merchant_id == merchant_id,
            Transaction.type == 'consume',
            Transaction.created_at >= today_start,
            Transaction.created_at <= today_end
        ).scalar() or 0,
    }
    
    page = request.args.get('page', 1, type=int)
    transactions = Transaction.query.filter_by(merchant_id=merchant_id).order_by(
        Transaction.created_at.desc()
    ).paginate(page=page, per_page=10, error_out=False)
    
    return render_template('merchant/detail.html', merchant=merchant_obj, 
                           today_stats=today_stats, transactions=transactions)

@merchant.route('/settlements')
@login_required
def settlements():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    merchant_id = request.args.get('merchant_id', 0, type=int)
    status = request.args.get('status', '')
    
    query = MerchantSettlement.query
    
    if current_user.has_role('merchant'):
        merchant_obj = Merchant.query.filter_by(contact_person=current_user.name).first()
        if merchant_obj:
            query = query.filter_by(merchant_id=merchant_obj.id)
    elif merchant_id:
        query = query.filter_by(merchant_id=merchant_id)
    
    if status:
        query = query.filter(MerchantSettlement.status == status)
    
    settlements = query.order_by(MerchantSettlement.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    merchants = Merchant.query.filter_by(status='active').all()
    
    return render_template('merchant/settlements.html', settlements=settlements,
                           merchant_id=merchant_id, status=status, merchants=merchants)

@merchant.route('/settlement/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_settlement():
    if request.method == 'POST':
        merchant_id = request.form.get('merchant_id', type=int)
        start_date_str = request.form.get('start_date')
        end_date_str = request.form.get('end_date')
        
        merchant_obj = Merchant.query.get_or_404(merchant_id)
        
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d') + timedelta(days=1)
        
        transactions = Transaction.query.filter(
            Transaction.merchant_id == merchant_id,
            Transaction.type == 'consume',
            Transaction.created_at >= start_date,
            Transaction.created_at < end_date,
            Transaction.status == 'completed'
        ).all()
        
        total_amount = sum(float(t.amount) for t in transactions)
        fee_rate = 0.005
        fee_amount = total_amount * fee_rate
        net_amount = total_amount - fee_amount
        
        settlement = MerchantSettlement(
            settlement_id=generate_settlement_id(),
            merchant_id=merchant_id,
            start_date=start_date,
            end_date=end_date - timedelta(days=1),
            total_transactions=len(transactions),
            total_amount=total_amount,
            fee_amount=fee_amount,
            net_amount=net_amount,
            status='pending'
        )
        
        db.session.add(settlement)
        db.session.commit()
        
        log_action('创建结算', f'为商户 {merchant_obj.name} 创建结算，金额：{total_amount}')
        flash('结算单创建成功', 'success')
        
        return redirect(url_for('merchant.settlement_detail', settlement_id=settlement.id))
    
    merchants = Merchant.query.filter_by(status='active').all()
    
    return render_template('merchant/settlement_form.html', merchants=merchants, settlement=None)

@merchant.route('/settlement/<int:settlement_id>')
@login_required
def settlement_detail(settlement_id):
    settlement = MerchantSettlement.query.get_or_404(settlement_id)
    
    if not current_user.has_role('admin'):
        merchant_obj = Merchant.query.filter_by(contact_person=current_user.name).first()
        if not merchant_obj or settlement.merchant_id != merchant_obj.id:
            flash('您没有权限查看此结算', 'danger')
            return redirect(url_for('main.index'))
    
    start_dt = settlement.start_date
    end_dt = settlement.end_date + timedelta(days=1)
    
    transactions = Transaction.query.filter(
        Transaction.merchant_id == settlement.merchant_id,
        Transaction.type == 'consume',
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt,
        Transaction.status == 'completed'
    ).order_by(Transaction.created_at.desc()).all()
    
    return render_template('merchant/settlement_detail.html', settlement=settlement, 
                           transactions=transactions)

@merchant.route('/settlement/<int:settlement_id>/process', methods=['POST'])
@login_required
@admin_required
def process_settlement(settlement_id):
    settlement = MerchantSettlement.query.get_or_404(settlement_id)
    
    if settlement.status != 'pending':
        flash('该结算已处理', 'warning')
        return redirect(url_for('merchant.settlement_detail', settlement_id=settlement_id))
    
    settlement.status = 'completed'
    settlement.processed_by = current_user.id
    settlement.processed_at = datetime.utcnow()
    
    settlement.merchant.last_settlement_date = datetime.utcnow()
    
    db.session.commit()
    
    log_action('处理结算', f'处理结算：{settlement.settlement_id}，商户：{settlement.merchant.name}')
    flash('结算处理完成', 'success')
    
    return redirect(url_for('merchant.settlement_detail', settlement_id=settlement_id))
