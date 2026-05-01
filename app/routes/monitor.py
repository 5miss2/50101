from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from sqlalchemy import func, and_
from app import db
from app.models import User, Card, Transaction, AbnormalTransaction, SystemLog
from app.routes.main import admin_required

monitor = Blueprint('monitor', __name__)

def log_action(action, details, level='info'):
    log = SystemLog(
        level=level,
        module='监控中心',
        action=action,
        user_id=current_user.id,
        ip_address=request.remote_addr,
        details=details
    )
    db.session.add(log)
    db.session.commit()

@monitor.route('/dashboard')
@login_required
@admin_required
def dashboard():
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = datetime.combine(today, datetime.max.time())
    
    stats = {
        'pending': AbnormalTransaction.query.filter_by(status='pending').count(),
        'processing': AbnormalTransaction.query.filter_by(status='processing').count(),
        'resolved': AbnormalTransaction.query.filter_by(status='resolved').count(),
        'dismissed': AbnormalTransaction.query.filter_by(status='dismissed').count(),
        'today_count': AbnormalTransaction.query.filter(
            AbnormalTransaction.created_at >= today_start
        ).count(),
    }
    
    risk_stats = db.session.query(
        AbnormalTransaction.risk_level,
        func.count(AbnormalTransaction.id).label('count')
    ).filter(
        AbnormalTransaction.status == 'pending'
    ).group_by(AbnormalTransaction.risk_level).all()
    
    type_stats = db.session.query(
        AbnormalTransaction.abnormal_type,
        func.count(AbnormalTransaction.id).label('count')
    ).filter(
        AbnormalTransaction.status == 'pending'
    ).group_by(AbnormalTransaction.abnormal_type).all()
    
    return render_template('monitor/dashboard.html', 
                           stats=stats,
                           risk_stats=risk_stats,
                           type_stats=type_stats)

@monitor.route('/abnormal-list')
@login_required
@admin_required
def abnormal_list():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    status = request.args.get('status', 'pending')
    risk_level = request.args.get('risk_level', '')
    
    query = AbnormalTransaction.query
    
    if status:
        query = query.filter(AbnormalTransaction.status == status)
    if risk_level:
        query = query.filter(AbnormalTransaction.risk_level == risk_level)
    
    abnormal_trans = query.order_by(
        AbnormalTransaction.created_at.desc()
    ).paginate(page=page, per_page=per_page, error_out=False)
    
    return render_template('monitor/abnormal_list.html', 
                           abnormal_trans=abnormal_trans,
                           status=status,
                           risk_level=risk_level)

@monitor.route('/abnormal/<int:abnormal_id>')
@login_required
@admin_required
def abnormal_detail(abnormal_id):
    abnormal = AbnormalTransaction.query.get_or_404(abnormal_id)
    transaction = Transaction.query.get(abnormal.transaction_id)
    card = Card.query.get(abnormal.card_id) if abnormal.card_id else None
    user = User.query.get(abnormal.user_id) if abnormal.user_id else None
    
    related_transactions = []
    if card:
        related_transactions = Transaction.query.filter(
            Transaction.card_id == card.id,
            Transaction.created_at >= abnormal.created_at - timedelta(hours=24),
            Transaction.created_at <= abnormal.created_at + timedelta(hours=24)
        ).order_by(Transaction.created_at.desc()).limit(20).all()
    
    return render_template('monitor/abnormal_detail.html',
                           abnormal=abnormal,
                           transaction=transaction,
                           card=card,
                           user=user,
                           related_transactions=related_transactions)

@monitor.route('/abnormal/<int:abnormal_id>/process', methods=['POST'])
@login_required
@admin_required
def process_abnormal(abnormal_id):
    abnormal = AbnormalTransaction.query.get_or_404(abnormal_id)
    action = request.form.get('action')
    notes = request.form.get('notes', '')
    
    if action == 'process':
        abnormal.status = 'processing'
        flash('已标记为处理中', 'info')
    elif action == 'resolve':
        abnormal.status = 'resolved'
        abnormal.handled_by = current_user.id
        abnormal.handled_at = datetime.utcnow()
        abnormal.handling_notes = notes
        flash('异常交易已标记为已解决', 'success')
    elif action == 'dismiss':
        abnormal.status = 'dismissed'
        abnormal.handled_by = current_user.id
        abnormal.handled_at = datetime.utcnow()
        abnormal.handling_notes = notes
        flash('异常交易已标记为忽略', 'info')
    elif action == 'freeze_card':
        card = Card.query.get(abnormal.card_id)
        if card:
            card.status = 'frozen'
            abnormal.status = 'resolved'
            abnormal.handled_by = current_user.id
            abnormal.handled_at = datetime.utcnow()
            abnormal.handling_notes = f'已冻结卡片: {notes}'
            db.session.add(card)
            flash('卡片已冻结，异常交易已解决', 'success')
        else:
            flash('卡片不存在', 'danger')
            return redirect(url_for('monitor.abnormal_detail', abnormal_id=abnormal_id))
    
    db.session.commit()
    log_action('处理异常交易', f'处理异常交易 ID:{abnormal_id}，动作:{action}')
    
    return redirect(url_for('monitor.abnormal_detail', abnormal_id=abnormal_id))

@monitor.route('/realtime-alerts')
@login_required
@admin_required
def realtime_alerts():
    return render_template('monitor/realtime_alerts.html')

@monitor.route('/api/check-abnormal', methods=['POST'])
def api_check_abnormal():
    data = request.get_json()
    transaction_id = data.get('transaction_id')
    
    if not transaction_id:
        return jsonify({'success': False, 'message': '缺少交易ID'}), 400
    
    trans = Transaction.query.get(transaction_id)
    if not trans:
        return jsonify({'success': False, 'message': '交易不存在'}), 404
    
    card = Card.query.get(trans.card_id)
    if not card:
        return jsonify({'success': False, 'message': '卡片不存在'}), 404
    
    threshold = 500.0
    count_threshold = 3
    interval_minutes = 5
    
    alerts = []
    
    if float(trans.amount) > threshold:
        alerts.append({
            'type': '大额交易',
            'risk_level': 'high',
            'description': f'交易金额 {trans.amount} 超过阈值 {threshold}'
        })
    
    time_start = trans.created_at - timedelta(minutes=interval_minutes)
    recent_trans = Transaction.query.filter(
        Transaction.card_id == card.id,
        Transaction.id != trans.id,
        Transaction.created_at >= time_start,
        Transaction.type == 'consume'
    ).count()
    
    if recent_trans >= count_threshold:
        alerts.append({
            'type': '频繁交易',
            'risk_level': 'medium',
            'description': f'{interval_minutes}分钟内交易 {recent_trans} 次，超过阈值 {count_threshold}'
        })
    
    if alerts:
        for alert in alerts:
            abnormal = AbnormalTransaction(
                transaction_id=trans.id,
                card_id=card.id,
                user_id=card.user_id,
                abnormal_type=alert['type'],
                description=alert['description'],
                risk_level=alert['risk_level'],
                status='pending'
            )
            db.session.add(abnormal)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'has_abnormal': True,
            'alerts': alerts
        })
    
    return jsonify({
        'success': True,
        'has_abnormal': False
    })

@monitor.route('/api/pending-count')
@login_required
@admin_required
def api_pending_count():
    count = AbnormalTransaction.query.filter_by(status='pending').count()
    return jsonify({'count': count})

@monitor.route('/api/latest-alerts')
@login_required
@admin_required
def api_latest_alerts():
    limit = request.args.get('limit', 10, type=int)
    
    alerts = AbnormalTransaction.query.filter_by(
        status='pending'
    ).order_by(
        AbnormalTransaction.created_at.desc()
    ).limit(limit).all()
    
    result = []
    for alert in alerts:
        trans = Transaction.query.get(alert.transaction_id)
        card = Card.query.get(alert.card_id)
        user = User.query.get(alert.user_id)
        
        result.append({
            'id': alert.id,
            'abnormal_type': alert.abnormal_type,
            'risk_level': alert.risk_level,
            'description': alert.description,
            'created_at': alert.created_at.isoformat(),
            'transaction_id': alert.transaction_id,
            'card_number': card.card_number if card else None,
            'user_name': user.name if user else None,
            'amount': float(trans.amount) if trans else None
        })
    
    return jsonify({'alerts': result})
